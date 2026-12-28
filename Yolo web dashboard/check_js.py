with open('templates/home.html', 'r', encoding='utf-8') as f:
    c = f.read()
import re
blocks = re.findall(r'<script>(.*?)</script>', c, re.DOTALL)
for i, b in enumerate(blocks):
    print(f'Block {i}: length {len(b)}, open={b.count("{")}, close={b.count("}")}')

