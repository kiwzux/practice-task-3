from pathlib import Path
import re
root=Path(__file__).resolve().parent
for path in root.glob('*.md'):
    for ref in re.findall(r'\]\((<[^>]+>|[^)]+)\)',path.read_text()):
        ref=ref.strip('<>')
        if re.match(r'\w+://|#',ref):continue
        assert (path.parent/ref.split('#')[0]).exists(),(path.name,ref)
assert not (root/'db').exists(), 'Исходный дамп не должен находиться в публичном комплекте'
print('Локальные ссылки и комплект публикации проверены.')
