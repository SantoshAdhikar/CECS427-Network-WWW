# Assignment: Information Network and the WWW — Web Crawler + PageRank

This project builds a directed information network by either **crawling** a domain starting from seed URLs or **loading** a `.gml` file.  
It then computes **PageRank**, generates a **log–log degree plot**, and can save both the graph and ranking results.



## Files Included
- `page_rank.py` — Main program (crawler + PageRank + plotting)
- `crawler.txt` — Crawl settings (max nodes, domain, seeds)
- `out_graph.gml` — Graph produced by the crawler (optional)
- `node_rank.txt` — PageRank results (optional)
- `crawler_graph.png` — Graph visualization (optional)
- `LogLog_1000-Nodes.png` — Log–log degree plot (optional)


## Installation (Windows PowerShell)
```bash
python -m venv .venv
. .venv/Scripts/activate
pip install networkx matplotlib requests beautifulsoup4


crawler.txt Format
100
https://dblp.org
https://dblp.org/pid/e/PErdos.html
https://dblp.org/pid/s/PaulGSpirakis.html
https://dblp.org/pid/89/8192.html


Notes: Only same-domain HTML pages are included, CSS, JS, images, PDFs, and binary files are ignored,

Basic robots.txt rules are respected, A warning appears if the resulting graph looks like a star (hub-heavy)

Crawl the domain + compute PageRank + save everything:
One line PowerShell command: 
python ./page_rank.py --crawler crawler.txt --loglogplot --crawler_graph out_graph.gml --pagerank_values node_rank.txt --save_graph_png crawler_graph.png --save_loglog LogLog_1000-Nodes.png


existing graph instead of crawling: 
python ./page_rank.py --input graph.gml --loglogplot --pagerank_values node_rank.txt
