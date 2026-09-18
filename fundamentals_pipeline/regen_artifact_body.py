# 아티팩트 게시용 본문 추출.
#
# ★ 2026-09-06 — 여기에 오래된 결함이 하나 있었다.
#   예전 판은 줄 번호로 잘랐고(`lines[210:-2]`), 210행은 <body> 다음 줄이었다.
#   즉 <head> 안의 <style> 전체가 **게시본에서 통째로 빠져 있었다.**
#   아티팩트로 열면 카드도 색도 탭 스타일도 없는 맨 HTML이 떴다는 뜻이다
#   (사용자가 "가시성이 너무 안 좋다"고 한 화면이 바로 이것이었다).
#   워크스페이스의 portfolio-dashboard.html은 <head>가 붙어 있어 멀쩡했으므로
#   로컬로 열어 보는 것만으로는 드러나지 않는 종류의 결함이었다.
#
#   아티팩트 도구는 <!doctype>/<html>/<head>/<body> 골격을 붙여 주되
#   **파일 맨 앞의 <title>과 <style>은 그대로 head로 올려 준다.** 그래서
#   지금은 제목 + 스타일 + 본문 순서로 내보낸다.
#
#   줄 번호도 더는 안 쓴다 — 9j층이 CSS를 몇 줄 더하자 그 자리에서 깨졌다.
#   줄 번호는 사실이 아니라 그때의 우연이었다. 이제 태그를 찾아 자른다.
import re

src = open('portfolio-dashboard.html', encoding='utf-8').read()
assert src.startswith('<!DOCTYPE html>'), '문서 머리가 다르다'

title = re.search(r'<title>(.*?)</title>', src, re.S)
styles = re.findall(r'<style[^>]*>.*?</style>', src[:src.index('</head>')], re.S)
body = src[src.index('<body>') + len('<body>'):src.rindex('</body>')].strip()

assert title, '<title>이 없다'
assert styles, '<head>에 <style>이 없다 — 스타일 없이 게시하면 안 된다'
assert '<div class="viz-root">' in body, '본문 루트를 못 찾았다'
assert '</html>' not in body, '</html>이 본문에 남았다'

out = (f'<title>{title.group(1)}</title>\n'
       + '\n'.join(styles) + '\n\n' + body)

# 스타일이 실제로 실려 나가는지 값으로 확인한다 — 이 검사가 위 결함을 잡는다.
assert '.viz-root' in out and '.tabbar' in out and 'details.warn' in out, \
    '핵심 스타일 규칙이 게시본에 없다'

open('artifact_publish_body.html', 'w', encoding='utf-8').write(out)
print('wrote artifact_publish_body.html', len(out), 'chars',
      f'(스타일 {len("".join(styles)):,}자 포함)')
