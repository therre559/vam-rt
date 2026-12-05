"""fetch_models.py - download models from Hugging Face into the user's own Hugging Face cache, and say what is going on.

  python fetch_models.py check    <repo> [<repo> ...]     are they all here? (nothing is downloaded)
  python fetch_models.py download <repo> [<repo> ...]     get what is missing; an interrupted download continues

Started by install.ps1 (step 12). 3 Dec, the owner: on the laptop this download showed nothing for over 15 minutes. So while
a model comes down, one line every 20 seconds says: time so far, how much is here against the total, the speed. If nothing
has been counted for a minute it says so, both ways (stalled, or files still being assembled), and that it is still trying;
when the count moves again it says that too. It reports only:
nothing is given up or stopped here that was not before.

Lines start with a tag: NOTE, ...., OK, FAIL. The last line is the verdict install.ps1 shows; exit code 0 = all here.
"""
import os
import sys
import threading
import time

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")       # bars are for a console; these lines also go to a log
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

EVERY = 20          # seconds between status lines
STALL = 60          # seconds without new data before it is called stalled


def say(tag, text):
    print("%-4s %s" % (tag, text), flush=True)


def folder_mb(*folders):
    n = 0
    for folder in folders:
        for root, _dirs, files in os.walk(folder):
            for f in files:
                try:
                    n += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
    return n / 2 ** 20


def clock(sec):
    return "%d:%02d" % (sec // 60, sec % 60)


def minutes(n):
    return "%d minute%s" % (n, "" if n == 1 else "s")


def plain(e):
    """An exception in words a user can act on."""
    name, text = type(e).__name__, str(e)
    low = (name + " " + text).lower()
    if "gated" in low or "401" in low or "403" in low:
        return ("Hugging Face refused access to this model (it now asks for an account and an approval). Open its page in a "
                "browser, sign in, press 'Agree and access repository', and run the installer again once you have access.")
    if "no space" in low or "errno 28" in low:
        return "the disk is full. Free some space (this model's size is given above) and run the installer again."
    if any(w in low for w in ("connection", "timeout", "timed out", "resolve", "ssl", "offline", "network", "max retries")):
        return ("the connection to Hugging Face failed (%s). Check the internet connection, a VPN or a firewall, and run the "
                "installer again: the download continues where it stopped." % name)
    return "%s: %s" % (name, text[:300])


def repo_folders(repo):
    from huggingface_hub import constants
    hub = os.path.join(constants.HF_HUB_CACHE, "models--" + repo.replace("/", "--"))
    return hub, getattr(constants, "HF_XET_CACHE", None) or os.path.join(os.path.dirname(constants.HF_HUB_CACHE), "xet")


def download(repo):
    from huggingface_hub import snapshot_download
    total = 0.0
    try:
        from huggingface_hub import HfApi
        total = sum((f.size or 0) for f in HfApi().model_info(repo, files_metadata=True).siblings) / 2 ** 20
    except Exception:
        pass
    hub, xet = repo_folders(repo)
    # What is measured: this model's own folder, plus the shared download cache of Hugging Face's transfer library, which
    # fills first on some versions. "Here already" is the model folder alone.
    here = folder_mb(os.path.join(hub, "blobs"))
    base = folder_mb(hub, xet)
    size = ("%.1f GB" % (total / 1024)) if total else "size not known"
    say("NOTE", "%s: %s to download%s. At 10 MB a second that is about %s; a status line follows every %d seconds."
        % (repo, size, (" (%.1f GB of it is here already)" % (here / 1024)) if here > 1 else "",
           minutes(max(1, round((total - here) / 10 / 60))) if total else "a few minutes", EVERY))
    stop = threading.Event()

    def report():
        t0, last, last_change, stalled = time.time(), base, time.time(), False
        while not stop.wait(EVERY):
            now = folder_mb(hub, xet)
            got = max(0.0, now - base) + here
            speed = max(0.0, now - last) / EVERY
            if now > last + 0.01:
                if stalled:
                    say("....", "%s: data is arriving again" % repo)
                    stalled = False
                last_change = time.time()
            if total:
                say("....", "%s: %s so far, %.0f of %.0f MB (%d%%), %.1f MB a second"
                    % (repo, clock(time.time() - t0), min(got, total), total, min(100, 100 * got / total), speed))
            else:
                say("....", "%s: %s so far, %.0f MB, %.1f MB a second" % (repo, clock(time.time() - t0), got, speed))
            if not stalled and time.time() - last_change >= STALL:
                stalled = True
                # 4 Dec (the laptop install of 3 Dec): this was printed twice while the encoder arrived at 9 MB a second. The
                # count only sees a file once the downloader has put it in place, so it stands still for minutes and then
                # jumps by a gigabyte or two. The notice reads both ways, like step 3's.
                say("....", "%s: the count has not moved for a minute. Either the download has stalled, or files are still "
                    "arriving and being assembled, which this count only sees once a file is put in place (normal for the "
                    "large files: the count then jumps by a gigabyte or two). Nothing has been stopped; it is still trying. "
                    "If this goes on for more than 15 minutes, check the internet connection." % repo)
            last = now

    th = threading.Thread(target=report, daemon=True)
    th.start()
    t0 = time.time()
    try:
        snapshot_download(repo_id=repo)
        say("OK", "%s: here (%s)" % (repo, clock(time.time() - t0)))
        return None
    except Exception as e:
        say("FAIL", "%s: the download has stopped. %s" % (repo, plain(e)))
        return "%s (%s)" % (repo, type(e).__name__)
    finally:
        stop.set()


def main():
    mode, repos = sys.argv[1], sys.argv[2:]
    from huggingface_hub import snapshot_download
    missing = []
    for repo in repos:
        try:
            snapshot_download(repo_id=repo, local_files_only=True)
        except Exception as e:
            if mode == "check":
                missing.append("%s (%s)" % (repo, type(e).__name__))
            else:
                err = download(repo)
                if err:
                    missing.append(err)
    print("; ".join(missing) if missing else "all here in the Hugging Face cache: " + ", ".join(repos), flush=True)
    return 3 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
