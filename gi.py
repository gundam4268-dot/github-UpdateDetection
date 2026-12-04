import os, re, sys, json, time, threading, subprocess, argparse

BASE_DIR = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.path.join(BASE_DIR, 'config.json')
DL_DIR = os.path.join(BASE_DIR, 'downloads')
VBS_FILE = os.path.join(BASE_DIR, '後台啟動監控.vbs')
PID_FILE = os.path.join(BASE_DIR, 'bg.pid')
os.makedirs(DL_DIR, exist_ok=True)

def load_cfg():
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE, 'r', encoding='utf-8') as f: return json.load(f)
        except: pass
    return {'urls': [], 'sec': 300, 'vbs': True}

def save_cfg(c):
    with open(CFG_FILE, 'w', encoding='utf-8') as f: json.dump(c, f, indent=2, ensure_ascii=False)

def is_bg_alive():
    if not os.path.exists(PID_FILE): return False
    try:
        with open(PID_FILE, 'r') as f: pid = int(f.read().strip())
        res = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH'], capture_output=True, text=True, creationflags=0x08000000)
        return str(pid) in res.stdout
    except: return False

def stop_vbs():
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, 'r') as f: pid = int(f.read().strip())
            subprocess.run(['taskkill', '/F', '/PID', str(pid), '/T'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
            os.remove(PID_FILE)
        except: pass
    subprocess.run(['taskkill', '/F', '/IM', 'wscript.exe'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    print('>>> 已關掉背景 VBS 監控！')

def run_vbs_async(auto=True):
    def _task():
        exe = os.path.basename(sys.executable) if getattr(sys, 'frozen', False) else 'gi.exe'
        if not os.path.exists(VBS_FILE):
            with open(VBS_FILE, 'w', encoding='utf-8') as f:
                f.write(f'Set WshShell = CreateObject("WScript.Shell")\r\nWshShell.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)\r\nWshShell.Run """{exe}"" --bg", 0, False\r\n')
        if auto and not is_bg_alive():
            subprocess.Popen(['wscript.exe', VBS_FILE], cwd=BASE_DIR)
    threading.Thread(target=_task, daemon=True).start()

def curl_text(url):
    res = subprocess.run(['curl', '-L', '-s', '-A', 'Mozilla/5.0', url], capture_output=True, text=True, encoding='utf-8', errors='ignore', timeout=20, creationflags=0x08000000)
    return res.stdout if res.returncode == 0 else ''

def dl_repo(url, states, force=False):
    m = re.search(r'github\.com/([^/]+)/([^/]+)', url.strip())
    if not m: return
    owner, repo = m.group(1), m.group(2).replace('.git', '')
    key = f'{owner}/{repo}'
    if force: print(f'[{time.strftime("%H:%M:%S")}] 正在檢查：{key} ...')

    tag, files = '', []
    # 直接抓網頁 Atom 訂閱源，完全不受 API 60 次上限限制
    atom = curl_text(f'https://github.com{key}/releases.atom')
    t_match = re.search(rf'/{re.escape(key)}/releases/tag/([^"<\s]+)', atom)
    if t_match:
        tag = t_match.group(1)
        exp_html = curl_text(f'https://github.com{key}/releases/expanded_assets/{tag}')
        for path in dict.fromkeys(re.findall(rf'href="(/[^/]+/[^/]+/releases/download/{re.escape(tag)}/[^"]+)"', exp_html)):
            files.append((f'https://github.com{path}', f"{repo}_{tag}_{path.split('/')[-1]}"))
        if not files:
            files.append((f'https://github.com{key}/archive/refs/tags/{tag}.zip', f'{repo}_{tag}_source.zip'))

    # 若專案無 Release，改抓最新 Commit 原始碼
    if not tag:
        c_atom = curl_text(f'https://github.com{key}/commits.atom')
        c_match = re.search(rf'/{re.escape(key)}/commit/([0-9a-f]{{40}})', c_atom)
        if c_match:
            sha = c_match.group(1)
            tag = sha[:7]
            files.append((f'https://github.com{key}/archive/{sha}.zip', f'{repo}_{tag}_source.zip'))

    if not tag or not files:
        if force: print(f'[{time.strftime("%H:%M:%S")}] 無法讀取 {key}（請確認網址是否公開或網路連線）')
        return

    if force or (key in states and states[key] != tag):
        states[key] = tag
        for u, fn in files:
            save_path = os.path.join(DL_DIR, fn)
            print(f'[{time.strftime("%H:%M:%S")}] 正在下載：{fn} ...')
            subprocess.run(['curl', '-L', '-f', '-s', '-o', save_path, '-A', 'Mozilla/5.0', u], timeout=180, creationflags=0x08000000)
            size_kb = os.path.getsize(save_path) // 1024 if os.path.exists(save_path) else 0
            print(f'[{time.strftime("%H:%M:%S")}] 下載完成 ({size_kb} KB)：{fn}')
    elif key not in states:
        states[key] = tag

def input_urls():
    print('\n請輸入 GitHub 網址（每行一個，輸入完直接按 Enter 結束）：')
    urls = []
    while True:
        u = input(f'網址 {len(urls)+1} > ').strip().rstrip('/')
        if not u: break
        if 'https://github.com' in u and u not in urls: urls.append(u)
    return urls

def main():
    c = load_cfg()
    run_vbs_async(c.get('vbs', True))
    if not c.get('urls'):
        c['urls'] = input_urls()
        if not c['urls']: return
        save_cfg(c)
    while True:
        c = load_cfg()
        print(f'\n================ 主選單 ================')
        print(f'自動 VBS：{"開啟" if c.get("vbs", True) else "關閉"} ｜ 間隔：{c.get("sec", 300)} 秒')
        for i, u in enumerate(c['urls'], 1): print(f'  {i}. {u}')
        print('----------------------------------------')
        print('[1] 立即下載全部最新版\n[2] 新增網址\n[3] 刪除網址\n[4] 切換「開啟 exe 時自動啟動 VBS」\n[5] 立即關掉背景 VBS 監控\n[0] 退出程式')
        ch = input('請輸入選項 > ').strip()
        if ch == '1':
            st = {}
            for u in dict.fromkeys(c['urls']): dl_repo(u, st, True)
            print('>>> 全部檢查與下載任務結束！')
        elif ch == '2':
            for u in input_urls():
                if u not in c['urls']: c['urls'].append(u)
            save_cfg(c)
            print('>>> 已新增網址！')
        elif ch == '3':
            idx = input('請輸入要刪除的網址編號（輸入 0 取消）> ').strip()
            if idx.isdigit() and 1 <= int(idx) <= len(c['urls']):
                removed = c['urls'].pop(int(idx) - 1)
                save_cfg(c)
                print(f'>>> 已刪除：{removed}')
        elif ch == '4':
            c['vbs'] = not c.get('vbs', True); save_cfg(c)
            print(f'>>> 自動啟動 VBS 已設為：{"開啟" if c["vbs"] else "關閉"}')
            if not c['vbs']: stop_vbs()
        elif ch == '5': stop_vbs()
        elif ch == '0': break

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--bg', action='store_true')
    if p.parse_args().bg:
        if is_bg_alive(): sys.exit(0)
        with open(PID_FILE, 'w') as f: f.write(str(os.getpid()))
        st = {}
        while True:
            c = load_cfg()
            for u in dict.fromkeys(c.get('urls', [])): dl_repo(u, st, False)
            time.sleep(max(30, int(c.get('sec', 300))))
    else:
        main()
