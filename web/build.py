import re
core = open('core.js').read()
assert '</script' not in core.lower()
html = open('index.src.html').read().replace('/*CORE*/', core)
open('index.html', 'w').write(html)
print(len(html), 'bytes')
