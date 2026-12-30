from pathlib import Path
import re
dist=Path('inline')
text=(dist/'index.html').read_text('utf8')
def inline(tag):
    if tag[1].startswith('data:'):
        return tag[0]
    src=(dist/tag[1]).read_text('utf8')
    if tag[1].endswith('.js'):
        return '<script type="module">'+src.replace('</script','<\\/script')+'</script>'
    return '<style>'+src+'</style>'
text=re.sub(r'<(?:script [^>]+src|link [^>]+href)="([^"]+)"[^>]*>(?:</script>)?',inline,text)
Path("Twine.html").write_text(text,encoding="utf8")

