#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import scipy as sp
import sys
import os
import time
from collections import deque, Counter
from urllib.parse import urljoin, urlparse, urldefrag

import networkx as nx
import matplotlib.pyplot as plt

# External deps for the lightweight crawler
try:
    import requests
    from bs4 import BeautifulSoup
    import urllib.robotparser as robotparser
except Exception:
    print("[error] Missing deps. Please `pip install requests beautifulsoup4`.", file=sys.stderr)
    raise

# -------------------------- I/O helpers --------------------------

def err(msg: str, code: int = 2) -> None:
    print(f"[error] {msg}", file=sys.stderr)
    sys.exit(code)

def warn(msg: str) -> None:
    print(f"[warn] {msg}", file=sys.stderr)

def read_gml_or_die(path: str) -> nx.DiGraph:
    if not os.path.exists(path):
        err(f"File not found: {path}")
    try:
        G = nx.read_gml(path)
    except Exception as e:
        err(f"Failed to read GML file '{path}': {e}")
    if len(G) == 0:
        err("Input graph is empty.")
    # Ensure directed, collapse parallel edges if needed
    if not isinstance(G, (nx.DiGraph, nx.MultiDiGraph)):
        G = nx.DiGraph(G)
    elif isinstance(G, nx.MultiDiGraph):
        G = nx.DiGraph(G)
    return G

# -------------------------- URL utilities --------------------------

def normalize_url(base_domain: str, url: str) -> str | None:
    """
    Normalize a URL: resolve relative paths against base domain,
    drop fragments, and enforce same scheme+host.
    """
    url, _ = urldefrag(url)
    parsed_domain = urlparse(base_domain)
    absolute = urljoin(base_domain, url)
    p = urlparse(absolute)
    if p.netloc != parsed_domain.netloc or p.scheme != parsed_domain.scheme:
        return None
    return absolute

def html_link_filter(href: str | None) -> bool:
    """Allow likely-HTML links; skip obvious binaries/static assets."""
    if not href:
        return False
    href = href.lower()
    bad_ext = (
        ".jpg",".jpeg",".png",".gif",".svg",".webp",".pdf",
        ".zip",".gz",".tar",".rar",".7z",
        ".mp3",".mp4",".avi",".mkv",".mov",
        ".css",".js",".ico",".bmp",".woff",".woff2",".ttf",".eot"
    )
    return not any(href.endswith(ext) for ext in bad_ext)

# -------------------------- Crawler --------------------------

def load_crawler_file(path: str):
    if not os.path.exists(path):
        err(f"crawler file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]
    except UnicodeDecodeError:
        with open(path, "r", encoding="ascii", errors="ignore") as f:
            lines = [line.strip() for line in f if line.strip()]

    if len(lines) < 2:
        err("crawler file must have at least 2 lines: n and domain.")

    try:
        max_nodes = int(lines[0])
    except ValueError:
        err("First line of crawler file must be an integer (max nodes).")

    domain = lines[1].rstrip("/")
    if not (domain.startswith("http://") or domain.startswith("https://")):
        err("Domain must include scheme (http:// or https://). Example: https://dblp.org")

    seeds = lines[2:] or [domain]
    return max_nodes, domain, seeds

def can_fetch(domain: str, url: str, rp_cache: dict) -> bool:
    """Respect robots.txt (best-effort)."""
    parsed = urlparse(domain)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    if robots_url not in rp_cache:
        rp = robotparser.RobotFileParser()
        try:
            rp.set_url(robots_url)
            rp.read()
        except Exception:
            rp = None
        rp_cache[robots_url] = rp
    rp = rp_cache[robots_url]
    if rp is None:
        return True
    try:
        return rp.can_fetch("*", url)
    except Exception:
        return True

def crawl_domain(crawler_txt: str,
                 max_edges_per_page: int = 50,
                 timeout: int = 20,
                 delay: float = 0.5) -> nx.DiGraph:
    """
    Breadth-first crawl within a single domain.
    - Nodes: HTML pages (URLs)
    - Edges: src -> tgt if src links to tgt (same domain)
    - Stops roughly at 'n' from crawler.txt
    """
    max_nodes, domain, seeds = load_crawler_file(crawler_txt)
    G = nx.DiGraph()
    rp_cache = {}

    seen = set()
    q = deque()

    for s in seeds:
        u = normalize_url(domain, s)
        if u:
            seen.add(u)
            q.append(u)

    headers = {"User-Agent": "CECS427-Crawler/1.0 (+edu use)"}

    while q and len(G) < max_nodes:
        src = q.popleft()
        if not can_fetch(domain, src, rp_cache):
            warn(f"robots.txt disallows: {src}")
            continue

        try:
            resp = requests.get(src, headers=headers, timeout=timeout)
        except Exception as e:
            warn(f"Fetch failed: {src} ({e})")
            continue

        ctype = resp.headers.get("Content-Type", "").lower()
        if "text/html" not in ctype:
            continue

        G.add_node(src)

        try:
            soup = BeautifulSoup(resp.text, "html.parser")
        except Exception as e:
            warn(f"Parse failed: {src} ({e})")
            continue

        outlinks = []
        for a in soup.find_all("a", href=True):
            href = a.get("href")
            if not html_link_filter(href):
                continue
            tgt = normalize_url(domain, href)
            if not tgt:
                continue
            outlinks.append(tgt)
            if len(outlinks) >= max_edges_per_page:
                break

        for tgt in outlinks:
            G.add_edge(src, tgt)
            if tgt not in seen and len(G) < max_nodes:
                seen.add(tgt)
                q.append(tgt)

        time.sleep(delay)  # be polite

    if len(G) == 0:
        err("Crawler produced an empty graph. Try different seeds or domain.")

    # soft guard against trivial star graphs
    total_edges = G.number_of_edges()
    if total_edges > 0:
        max_out = max((G.out_degree(n) for n in G.nodes()), default=0)
        if max_out / max(1, total_edges) > 0.6:
            warn("Crawl looks hub-like (possible star graph). Consider different seeds or deeper crawl.")

    return G

# -------------------------- Plotting & PR --------------------------

def plot_loglog_degree(G: nx.DiGraph,
                       title: str = "In-degree distribution (log–log)",
                       save_path: str | None = None) -> None:
    """Create and optionally save a log–log plot of in-degree distribution."""
    indeg = [d for _, d in G.in_degree()]
    freq = Counter(indeg)
    xs = sorted([k for k in freq.keys() if k > 0])  # ignore zeros for log scale
    ys = [freq[k] for k in xs]
    if not xs or not ys:
        warn("Not enough non-zero degrees to produce a log–log plot.")
        return

    plt.figure(figsize=(8, 6))
    plt.loglog(xs, ys, marker='o', linestyle='-')
    plt.xlabel("degree (log)")
    plt.ylabel("number of nodes (log)")
    plt.title("LogLog Plot")
    plt.tight_layout()
    if save_path:
        try:
            plt.savefig(save_path, dpi=220, bbox_inches="tight")
            print(f"[info] Log–log plot saved to: {save_path}")
        except Exception as e:
            warn(f"Could not save log–log plot: {e}")
    plt.show()

def save_network_png(G: nx.DiGraph, png_path: str, title: str = "Crawler Graph") -> None:
    """Save a spring-layout PNG of the graph (labels only if not too large)."""
    plt.figure(figsize=(10, 8))
    pos = nx.spring_layout(G, k=0.25, seed=7)
    nx.draw_networkx_nodes(G, pos, node_size=120, alpha=0.9)
    nx.draw_networkx_edges(G, pos, alpha=0.35, width=1.0)
    if G.number_of_nodes() <= 80:
        nx.draw_networkx_labels(G, pos, font_size=7)
    plt.title(title)
    plt.axis("off")
    plt.tight_layout()
    try:
        plt.savefig(png_path, dpi=220, bbox_inches="tight")
        print(f"[info] Graph PNG saved to: {png_path}")
    except Exception as e:
        warn(f"Could not save network PNG: {e}")
    plt.close()

def run_pagerank(G: nx.DiGraph, alpha: float = 0.85, max_iter: int = 100) -> dict:
    if isinstance(G, nx.MultiDiGraph):
        G = nx.DiGraph(G)  # collapse multiedges
    if len(G) == 0:
        err("Graph is empty; cannot run PageRank.")
    try:
        pr = nx.pagerank(G, alpha=alpha, max_iter=max_iter)
    except nx.PowerIterationFailedConvergence:
        err(f"PageRank did not converge within {max_iter} iterations.")
    return pr

# -------------------------- CLI --------------------------

def main():
    ap = argparse.ArgumentParser(description="Crawl a domain (or read .gml), compute PageRank, and plot/save degree log–log.")
    ap.add_argument("--crawler", type=str, default=None, help="Path to crawler.txt file (n, domain, seeds).")
    ap.add_argument("--input", type=str, default=None, help="Path to input directed graph .gml (used if --crawler omitted).")
    ap.add_argument("--loglogplot", action="store_true", help="Show log–log plot of in-degree distribution.")
    ap.add_argument("--crawler_graph", type=str, default=None, help="If crawling, save resulting graph to this GML path.")
    ap.add_argument("--pagerank_values", type=str, default=None, help="Write PageRank values to this file.")
    ap.add_argument("--alpha", type=float, default=0.85, help="PageRank damping factor (default 0.85).")
    ap.add_argument("--max-iter", type=int, default=100, help="PageRank max iterations (default 100).")
    # New export flags
    ap.add_argument("--save_loglog", type=str, default=None, help="Save the log–log plot PNG to this path.")
    ap.add_argument("--save_graph_png", type=str, default=None, help="Save a spring-layout PNG of the graph to this path.")
    args = ap.parse_args()

    # Choose data source
    if args.crawler:
        G = crawl_domain(args.crawler)
        if args.crawler_graph:
            try:
                nx.write_gml(G, args.crawler_graph)
                print(f"[info] Crawled graph saved to: {args.crawler_graph}")
            except Exception as e:
                warn(f"Could not save crawler graph: {e}")
    elif args.input:
        G = read_gml_or_die(args.input)
    else:
        err("You must provide either --crawler <file> or --input <graph.gml>.")

    # Optional PNG of the graph
    if args.save_graph_png:
        save_network_png(G, args.save_graph_png, title="Crawler Graph")

    # Optional log–log plot
    if args.loglogplot:
        plot_loglog_degree(G, save_path=args.save_loglog)

    # Run PageRank
    pr = run_pagerank(G, alpha=args.alpha, max_iter=args.max_iter)

    # Save PageRank values
    if args.pagerank_values:
        try:
            with open(args.pagerank_values, "w", encoding="utf-8") as f:
                for node, score in sorted(pr.items(), key=lambda kv: kv[1], reverse=True):
                    f.write(f"{node}\t{score:.8f}\n")
            print(f"[info] PageRank scores written to: {args.pagerank_values}")
        except Exception as e:
            warn(f"Could not write pagerank values: {e}")

    # Console summary
    print("\n=== SUMMARY ===")
    print(f"Nodes: {G.number_of_nodes()}, Edges: {G.number_of_edges()}")
    top10 = sorted(pr.items(), key=lambda kv: kv[1], reverse=True)[:10]
    print("Top-10 nodes by PageRank:")
    for u, s in top10:
        print(f"  {s:.6f}  {u}")

if __name__ == "__main__":
    main()
