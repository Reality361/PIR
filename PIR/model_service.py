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
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',router.PORT))==0:
            try:
                existing=router.models()
            except router.ModelError:
                raise SystemExit('Port 11439 in use, Cannot verify service compatibility. No processes started or stopped.') from None
            print('11439 Compatible service running, No need to restart. Existing service unchanged and no download started.')
            print('Open Models & data → Local models and click Detect Ollama. Installed models',', '.join(existing) or '(empty)')
            if (setup and semantic.RECOMMENDED not in existing) or (route_store is not None and codex_ollama.DEFAULT not in existing):
                print('To download the recommended model, stop the service with Ctrl+C, run this script again.')
            return
    cmd=shutil.which('ollama')
    local_appdata=os.environ.get('LOCALAPPDATA')
    if not cmd and local_appdata:
        exe=pathlib.Path(local_appdata)/'Programs'/'Ollama'/'ollama.exe'
        try:
            if exe.is_file():cmd=str(exe)
        except OSError:
            pass
    if not cmd:
        raise SystemExit('Ollama executable unavailable. Check the local installation or add Ollama to PATH.')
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
            if sock.connect_ex(('127.0.0.1',7897))==0 and yes('Using your 127.0.0.1:7897 proxy for downloads, Direct manifest connection?'):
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
            print('Ollama saves downloads in the folder above. Skip to use installed models.')
            if yes('Download from Ollama · '+target+(' (about 639 MB)' if setup else ' (about 1.4 GB)' if route_store is not None else '')+'?'):
                code=subprocess.run([cmd,'pull',target],env=env).returncode
                if code:
                    print('Download incomplete, Existing models preserved. Close this window and retry later.')
                names=router.models()
        print('Local models:',', '.join(names) or '(none)')
        if route_store is not None:
            cfg=codex_ollama.settings(route_store)
            if cfg['mode']!='off' and cfg['model'] in names:
                print('Current Codex Routing',cfg['model'],codex_ollama.MODES[cfg['mode']])
            elif target in names and yes('Allow local '+target+' to classify Codex task complexity, Save hybrid routing?'):
                try:
                    print('Checking model with a synthetic task, First load may take a while…',flush=True)
                    codex_ollama.configure(route_store,'hybrid',target)
                    print('Hybrid routing enabled. Run Codex.cmd, or open Router-Test.cmd for a local comparison.')
                except router.ModelError as e:
                    print('Settings unchanged.',e)
            print('In Models & data → Local models, configure routing tiers, answer and embedding models.')
        if setup and target in names:
            try:
                checked=semantic.validated(target)
                print('Embedding check passed, dimensions',checked['dim'])
                print('In Models & data, click Detect Ollama, select an embedding model, save and rebuild the index.')
            except router.ModelError as e:
                print('Embedding check failed.',e)
        print('Keep this window open. Press Ctrl+C to stop the service.',flush=True)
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
