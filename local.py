# Chạy trên máy cá nhân: phục vụ index.html ở localhost và đọc ảnh mọi mục của một địa điểm Google Maps.
#   python local.py login   mở Edge (hồ sơ riêng) để tự đăng nhập Google, đăng nhập xong thì ĐÓNG cửa sổ đó
#   python local.py         chạy trang ở http://localhost:8765
#   python local.py test    tự kiểm
# Cần: pip install playwright (dùng Edge có sẵn). Chưa đăng nhập thì Google chỉ cho 10 ảnh, không có mục.
import json, os, subprocess, sys, threading, urllib.parse, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765
HERE = os.path.dirname(os.path.abspath(__file__))
# Hồ sơ chứa cookie đăng nhập: để NGOÀI repo cho khỏi lỡ commit.
PROFILE = os.path.join(os.environ.get('LOCALAPPDATA', HERE), 'gmaps-photo-viewer', 'edge-profile')
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
SKIP = ('Video', 'Videos')
BUSY = threading.Lock()  # một hồ sơ Edge chỉ mở được một lần

# Lấy các ô ảnh đang có trong lưới (bỏ ô video: có nhãn thời lượng), rồi cuộn tới ô cuối.
GRAB = r"""() => {
  const a = [...document.querySelectorAll('a[data-photo-index]')];
  const out = a.filter(e => !/\d:\d\d/.test(e.textContent)).map(e =>
    (e.innerHTML.match(/https:\/\/lh\d\.googleusercontent\.com\/[^=&"\\)]+/) || [''])[0]).filter(Boolean);
  if (a.length) a[a.length - 1].scrollIntoView();
  return {out, n: a.length, last: a.length ? +a[a.length - 1].dataset.photoIndex : -1};
}"""


def is_maps(url):
    u = urllib.parse.urlparse(url)
    h = u.hostname or ''
    if u.scheme != 'https':
        return False
    if h == 'maps.app.goo.gl' or (h == 'goo.gl' and u.path.startswith('/maps')):
        return True
    if h in ('maps.google.com', 'maps.google.com.vn'):
        return True
    return h in ('google.com', 'www.google.com', 'google.com.vn', 'www.google.com.vn') and u.path.startswith('/maps')


def full(url):
    return url.split('=')[0] + '=s0'


def collect(page, limit):
    seen, stale, last = {}, 0, -1
    for _ in range(2000):
        r = page.evaluate(GRAB)
        before = len(seen)
        for u in r['out']:
            seen.setdefault(full(u))
        stale = stale + 1 if len(seen) == before and r['last'] == last else 0
        last = r['last']
        if len(seen) >= limit or stale >= 5 or (not r['n'] and stale >= 2):
            break
        page.mouse.move(200, 600)
        page.mouse.wheel(0, 1200)
        page.wait_for_timeout(700)
    return list(seen)[:limit]


def select(page, tab):
    """Bấm một mục và đợi nó thật sự được chọn: Google thỉnh thoảng lờ cú bấm, lưới vẫn là mục cũ."""
    for _ in range(5):
        if tab.get_attribute('aria-selected') == 'true':
            return True
        tab.evaluate('e => e.click()')  # tab nằm ngoài khung cuộn ngang vẫn bấm được
        page.wait_for_timeout(2500)
    return tab.get_attribute('aria-selected') == 'true'


def scrape(url, limit, emit):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            ctx = p.chromium.launch_persistent_context(PROFILE, channel='msedge', headless=True, locale='vi-VN',
                                                       viewport={'width': 1400, 'height': 1000})
        except Exception:
            raise RuntimeError('Không mở được Edge — còn cửa sổ đăng nhập đang mở thì đóng nó rồi thử lại.')
        try:
            page = ctx.new_page()
            page.goto(url, timeout=60000)
            grid, hero = page.locator('a[data-photo-index]'), page.locator('button[jsaction*="heroHeaderImage"]')
            grid.or_(hero).first.wait_for(timeout=30000)
            if page.locator('a[href*="ServiceLogin"]').count():
                raise RuntimeError('Chưa đăng nhập Google: chạy "python local.py login" trước.')
            if not grid.count():
                hero.first.click()
                grid.first.wait_for(timeout=30000)
            page.wait_for_timeout(2000)
            tabs = page.locator('button[role=tab][data-carousel-index]')
            names = [tabs.nth(i).get_attribute('aria-label') for i in range(tabs.count())] or ['Tất cả']
            emit({'names': [n for n in names if n not in SKIP]})
            for i, name in enumerate(names):
                if name in SKIP:
                    continue
                emit({'reading': name})
                if tabs.count() and not select(page, tabs.nth(i)):
                    emit({'skipped': name})
                    continue
                urls = collect(page, limit)
                if tabs.count() and tabs.nth(i).get_attribute('aria-selected') != 'true':
                    emit({'skipped': name})
                    continue
                emit({'cat': name, 'urls': urls})
        finally:
            ctx.close()


class H(BaseHTTPRequestHandler):
    def send(self, code, ctype, body=None):
        self.send_response(code)
        self.send_header('Content-Type', ctype + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if body is not None:
            self.wfile.write(body)

    def do_GET(self):
        # Chặn DNS rebinding: chỉ nhận đúng tên máy cục bộ.
        if self.headers.get('Host') not in (f'localhost:{PORT}', f'127.0.0.1:{PORT}'):
            return self.send(403, 'text/plain')
        u = urllib.parse.urlparse(self.path)
        if u.path == '/':  # chỉ phục vụ đúng file này, không mở cả thư mục
            with open(os.path.join(HERE, 'index.html'), 'rb') as f:
                return self.send(200, 'text/html', f.read())
        if u.path != '/place':
            return self.send(404, 'text/plain')
        # Header riêng: trang web khác không gửi được nếu không qua preflight (không trả lời) -> không gọi trộm.
        if self.headers.get('X-GPV') != '1':
            return self.send(403, 'text/plain')
        q = urllib.parse.parse_qs(u.query)
        url = q.get('url', [''])[0].strip()
        try:
            limit = max(1, min(int(q.get('max', ['500'])[0]), 5000))
        except ValueError:
            limit = 500
        if not is_maps(url):
            return self.send(400, 'text/plain', 'Cần link Google Maps (https) của một địa điểm.'.encode())
        if not BUSY.acquire(blocking=False):
            return self.send(409, 'text/plain', 'Đang đọc một địa điểm khác, đợi xong đã.'.encode())

        def emit(o):  # mỗi dòng một JSON để trang hiện dần
            self.wfile.write((json.dumps(o, ensure_ascii=False) + '\n').encode())
            self.wfile.flush()

        try:
            self.send(200, 'application/x-ndjson')
            try:
                scrape(url, limit, emit)
                emit({'done': True})
            except (BrokenPipeError, ConnectionError):
                pass  # đóng trang giữa chừng
            except Exception as e:
                emit({'error': str(e).split('\n')[0]})
        finally:
            BUSY.release()

    def log_message(self, *a):
        pass


def test():
    assert is_maps('https://maps.app.goo.gl/abc') and is_maps('https://www.google.com/maps/place/x')
    assert is_maps('https://maps.google.com/?cid=1')
    for bad in ('http://www.google.com/maps/x', 'https://evil.com/maps', 'file:///c:/x',
                'https://www.google.com/search?q=a', 'https://www.google.com.evil.com/maps'):
        assert not is_maps(bad), bad
    assert full('https://lh3.googleusercontent.com/p/AF1=w203-h135-k-no') == 'https://lh3.googleusercontent.com/p/AF1=s0'
    print('ok')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'test':
        test()
    elif cmd == 'login':
        subprocess.Popen([EDGE, '--user-data-dir=' + PROFILE, '--no-first-run', '--new-window',
                          'https://accounts.google.com/ServiceLogin?continue=https%3A%2F%2Fwww.google.com%2Fmaps'])
        print('Đăng nhập trong cửa sổ Edge vừa mở, xong thì đóng cửa sổ đó.')
    else:
        srv = ThreadingHTTPServer(('127.0.0.1', PORT), H)
        print(f'http://localhost:{PORT}  (Ctrl+C để tắt)')
        webbrowser.open(f'http://localhost:{PORT}')
        srv.serve_forever()
