"""Private Ollama companion. Only explicitly confirmed downloads. No global settings."""
import os
import pathlib
import shutil
import socket
import subprocess
import time
import router
import semantic

DEFAULT='qwen2.5:1.5b'


def yes(prompt):
    return input(prompt+' [y/N] ').strip().lower()=='y'


def serve(root,setup=False,route_store=None):
    import codex_ollama
    exe=pathlib.Path(os.environ.get('LOCALAPPDATA',''))/'Programs'/'Ollama'/'ollama.exe'
    cmd=str(exe) if exe.is_file() else shutil.which('ollama')
    if not cmd:
        raise SystemExit('Please install Ollama from https://ollama.com/download/windows and retry.')
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',router.PORT))==0:
            try:
                existing=router.models()
            except router.ModelError:
                raise SystemExit('端口 11439 已占用，无法确认兼容服务。未启动或停止任何进程。') from None
            print('11439 已有兼容服务，无需重复启动。未修改现有服务或下载模型。')
            print('请在「模型与数据 → 本机模型」检测并选择。现有模型',', '.join(existing) or '（空）')
            if (setup and semantic.RECOMMENDED not in existing) or (route_store is not None and codex_ollama.DEFAULT not in existing):
                print('若需下载推荐模型，先在原服务窗口按 Ctrl+C，再运行本脚本。')
            return
    folder=root/'models'
    temp=root/'temp'
    for path in (folder,temp):
        path.mkdir(exist_ok=True)
    env=dict(os.environ,OLLAMA_HOST=f'127.0.0.1:{router.PORT}', OLLAMA_MODELS=str(folder),
             OLLAMA_NO_CLOUD='1',OLLAMA_DEBUG='0',OLLAMA_NOPRUNE='1',TEMP=str(temp),TMP=str(temp),
             OLLAMA_NUM_PARALLEL='1')
    if setup or route_store is not None:
        with socket.socket() as sock:
            sock.settimeout(.5)
            if sock.connect_ex(('127.0.0.1',7897))==0 and yes('本次使用你的 127.0.0.1:7897 代理下载，模型清单直连？'):
                env.update(HTTPS_PROXY='http://127.0.0.1:7897',NO_PROXY='localhost,127.0.0.1,registry.ollama.ai')
    print('Model folder:',folder,flush=True)
    proc=subprocess.Popen([cmd,'serve'],env=env)
    try:
        for _ in range(60):
            if proc.poll() is not None:
                raise SystemExit('Ollama exited during startup.')
            try:
                names=router.models()
                break
            except router.ModelError:
                time.sleep(1)
        else:
            raise SystemExit('Ollama startup timed out.')
        target=codex_ollama.DEFAULT if route_store is not None else semantic.RECOMMENDED if setup else DEFAULT
        if target not in names and (setup or route_store is not None or not names):
            print('下载由 Ollama 完成，仅保存到上面的模型目录。跳过仍可使用已有模型。')
            if yes('从 Ollama 下载 '+target+('（约 639 MB）' if setup else '（约 1.4 GB）' if route_store is not None else '')+'？'):
                code=subprocess.run([cmd,'pull',target],env=env).returncode
                if code:
                    print('下载未完成，保留已有模型。稍后可关闭本窗口再运行同一脚本重试。')
                names=router.models()
        print('Local models:',', '.join(names) or '(none)')
        if route_store is not None:
            cfg=codex_ollama.settings(route_store)
            if cfg['mode']!='off' and cfg['model'] in names:
                print('当前 Codex 路由',cfg['model'],codex_ollama.MODES[cfg['mode']])
            elif target in names and yes('允许本机 '+target+' 判断 Codex 任务难度，保存混合路由设置？'):
                try:
                    print('正在用虚构任务验证模型，首次加载可能需要一些时间…',flush=True)
                    codex_ollama.configure(route_store,'hybrid',target)
                    print('混合路由已启用。用 Codex.cmd 运行，或打开 Router-Test.cmd 做本地对照。')
                except router.ModelError as e:
                    print('未更改配置。',e)
            print('在「模型与数据 → 本机模型」统一配置分档策略、回答及向量模型。')
        if setup and target in names:
            try:
                checked=semantic.validated(target)
                print('向量自检通过，维度',checked['dim'])
                print('在工作台的「模型与数据」点击检测，选择向量模型，保存配置并补建索引。')
            except router.ModelError as e:
                print('向量自检未通过。',e)
        print('保留此窗口。Ctrl+C 停止服务。',flush=True)
        proc.wait()
    except router.ModelError as e:
        raise SystemExit(str(e)) from None
    except KeyboardInterrupt:
        pass
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
