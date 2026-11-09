"""Isolated browser probe and execution."""
import html as html_lib
import http.server
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from html.parser import HTMLParser


MAX_REPORT_BYTES = 16 * 1024 * 1024
MAX_BROWSER_STDOUT_BYTES = 32 * 1024 * 1024
MAX_BROWSER_STDERR_BYTES = 2 * 1024 * 1024

NETWORK_GUARD = r"""
<script id="__REPORT_NETWORK_GUARD__">
(function(){
  var attempts = [];
  Object.defineProperty(window, '__REPORT_NETWORK_ATTEMPTS__', {
    value: attempts, configurable: false, writable: false
  });
  function record(kind, args) {
    var target = '';
    try { target = String(args && args.length ? args[0] : ''); } catch (ignored) {}
    attempts.push(kind + ':' + target);
  }
  if (typeof window.fetch === 'function') {
    window.fetch = function(){
      record('fetch', arguments);
      return Promise.reject(new TypeError('network disabled by report verifier'));
    };
  }
  if (window.XMLHttpRequest && window.XMLHttpRequest.prototype) {
    var xhrOpen = window.XMLHttpRequest.prototype.open;
    window.XMLHttpRequest.prototype.open = function(method, url){
      record('XMLHttpRequest', [url]);
      return xhrOpen.apply(this, arguments);
    };
  }
  ['WebSocket', 'EventSource'].forEach(function(name){
    var Original = window[name];
    if (typeof Original !== 'function') return;
    window[name] = function(){
      record(name, arguments);
      throw new TypeError('network disabled by report verifier');
    };
  });
  try {
    if (navigator && typeof navigator.sendBeacon === 'function') {
      Object.defineProperty(navigator, 'sendBeacon', {
        configurable: true,
        value: function(){ record('sendBeacon', arguments); return false; }
      });
    }
  } catch (ignored) {}
})();
</script>
"""

PROBE = r"""
<div id="__PROBE__" style="display:none"></div>
<script>
(function(){
  function runProbe(){
  /* Implementation-agnostic: covers the reference template (.langbar /
     [data-set-lang]), the Codex report standard (.language-bar / [data-language]),
     and plain #en/#he anchor switchers. */
  var TARGET_SEL = '[data-set-lang], [data-language], [href="#en"], [href="#he"]';
  function ctrl(){
    var bar = document.querySelector('.langbar, .language-bar, .language-switch');
    if (bar) return bar;
    var a = document.querySelector(TARGET_SEL);
    return a ? a.closest('nav,header,div,section') : null;
  }
  function targets(){
    var t = [].slice.call(document.querySelectorAll(TARGET_SEL));
    return t.filter(function(e){ return e.offsetParent !== null || e.getClientRects().length; });
  }
  function langKey(e){
    return (e.dataset && (e.dataset.setLang || e.dataset.language))
        || (e.getAttribute('href') || '').replace('#','');
  }
  function geom(){
    var c = ctrl(), t = targets();
    if (!c || !t.length) return null;
    var rs = t.map(function(e){ return e.getBoundingClientRect(); });
    var order = t.map(function(e, i){
      return { key: langKey(e), left: Math.round(rs[i].left) };
    }).sort(function(a,b){ return a.left - b.left; }).map(function(o){ return o.key; });
    return {
      groupLeft: Math.round(Math.min.apply(null, rs.map(function(r){return r.left;}))),
      groupRight: Math.round(Math.max.apply(null, rs.map(function(r){return r.right;}))),
      groupCenter: Math.round((Math.min.apply(null, rs.map(function(r){return r.left;}))
                    + Math.max.apply(null, rs.map(function(r){return r.right;}))) / 2),
      order: order.join(','),
      viewport: Math.round(document.documentElement.clientWidth)
    };
  }
  /* Requirement 3 (technical terms stay English and LTR) must be measured on whatever
     convention the report uses, not only this template's <bdi class="tech">. A report
     using bare <code> inside Hebrew prose has the same bidi exposure. Elements are
     reported as a COUNT so an absent convention yields SKIP, never a vacuous PASS. */
  function techAudit(){
    var els = [].slice.call(document.querySelectorAll('bdi.tech, .tech, .mono, code, kbd, samp'));
    var visible = els.filter(function(e){ return e.getClientRects().length; });
    var bad = visible.filter(function(e){ return getComputedStyle(e).direction !== 'ltr'; });
    var translated = visible.filter(function(e){ return /[\u0590-\u05ff]/.test(e.textContent); });
    return {
      total: visible.length,
      notLtr: bad.length,
      notEnglish: translated.length,
      sample: bad.concat(translated).slice(0, 3).map(function(e){
        return e.tagName.toLowerCase() + ':' + e.textContent.trim().slice(0, 40);
      })
    };
  }
  function numericAudit(){
    var visible = [].slice.call(document.querySelectorAll('.num, [data-number], [data-numeric]'))
      .filter(function(e){ return e.getClientRects().length; });
    return {
      total: visible.length,
      notLtr: visible.filter(function(e){ return getComputedStyle(e).direction !== 'ltr'; }).length
    };
  }
  function sharedEvidenceAudit(){
    var visible = [].slice.call(document.querySelectorAll('[data-bilingual-shared]'))
      .filter(function(e){ return e.getClientRects().length; });
    return {
      total: visible.length,
      notLtr: visible.filter(function(e){ return getComputedStyle(e).direction !== 'ltr'; }).length,
      pairedDescendants: visible.reduce(function(total, e){
        return total + e.querySelectorAll('[data-lang], .lang-panel[lang]').length;
      }, 0)
    };
  }
  function contentNodes(lang){
    return [].slice.call(document.querySelectorAll('[data-lang="' + lang + '"], .lang-panel[lang="' + lang + '"]'))
      .filter(function(e){
        return e !== document.documentElement && !e.matches(TARGET_SEL);
      });
  }
  function pairingAudit(){
    function signature(node){
      function walk(current){
        return [current.tagName.toLowerCase(), [].slice.call(current.children)
          .filter(function(child){ return !child.matches('script,style,template'); })
          .map(walk)];
      }
      return walk(node);
    }
    function unmarkedTextLeaves(){
      var selector = 'h1,h2,h3,h4,h5,h6,p,li,th,td,dt,dd,figcaption,caption,summary,blockquote';
      return [].slice.call(document.body.querySelectorAll(selector)).filter(function(node){
        var languageAncestor = node.closest('[data-lang], .lang-panel[lang]');
        if ((languageAncestor && languageAncestor !== document.documentElement)
            || node.closest('[data-bilingual-shared], .langbar, .language-bar, .language-switch')) {
          return false;
        }
        var clone = node.cloneNode(true);
        [].slice.call(clone.querySelectorAll(
          '[data-lang],.lang-panel[lang],[data-bilingual-shared],.tech,.mono,pre,code,kbd,samp,.num,[data-number],[data-numeric]'
        )).forEach(function(child){ child.remove(); });
        return /[A-Za-z\u0590-\u05ff]/.test(clone.textContent);
      });
    }
    var enPanels = [].slice.call(document.querySelectorAll('.lang-panel[lang="en"]'));
    var hePanels = [].slice.call(document.querySelectorAll('.lang-panel[lang="he"]'));
    if (enPanels.length || hePanels.length) {
      var leafSelector = 'h1,h2,h3,h4,h5,h6,p,li,th,td,dt,dd,figcaption,caption,summary,blockquote';
      function emptyLeaves(panel){
        return [].slice.call(panel.querySelectorAll(leafSelector)).filter(function(node){
          return !node.textContent.trim();
        }).length;
      }
      var enStructure = enPanels.length === 1 ? signature(enPanels[0]) : [];
      var heStructure = hePanels.length === 1 ? signature(hePanels[0]) : [];
      return {
        mode: 'panels',
        enPanels: enPanels.length,
        hePanels: hePanels.length,
        enText: enPanels.reduce(function(n, e){ return n + e.textContent.trim().length; }, 0),
        heText: hePanels.reduce(function(n, e){ return n + e.textContent.trim().length; }, 0),
        structureMatches: JSON.stringify(enStructure) === JSON.stringify(heStructure),
        enLeaves: enPanels.length === 1 ? enPanels[0].querySelectorAll(leafSelector).length : 0,
        heLeaves: hePanels.length === 1 ? hePanels[0].querySelectorAll(leafSelector).length : 0,
        enEmpty: enPanels.length === 1 ? emptyLeaves(enPanels[0]) : -1,
        heEmpty: hePanels.length === 1 ? emptyLeaves(hePanels[0]) : -1
      };
    }
    var nodes = contentNodes('en').concat(contentNodes('he'));
    var parents = [];
    nodes.forEach(function(node){
      if (node.parentElement && parents.indexOf(node.parentElement) < 0) parents.push(node.parentElement);
    });
    var groups = parents.map(function(parent){
      var children = [].slice.call(parent.children);
      var en = children.filter(function(e){ return e.getAttribute('data-lang') === 'en'; });
      var he = children.filter(function(e){ return e.getAttribute('data-lang') === 'he'; });
      return {
        en: en.length,
        he: he.length,
        enTags: en.map(function(e){ return e.tagName.toLowerCase(); }).join(','),
        heTags: he.map(function(e){ return e.tagName.toLowerCase(); }).join(','),
        empty: en.concat(he).filter(function(e){ return !e.textContent.trim(); }).length,
        structureMatches: en.length === he.length && en.every(function(node, index){
          return JSON.stringify(signature(node)) === JSON.stringify(signature(he[index]));
        })
      };
    }).filter(function(group){ return group.en || group.he; });
    var unmarked = unmarkedTextLeaves();
    return {
      mode: 'siblings',
      pairedGroups: groups.length,
      badGroups: groups.filter(function(group){
        return group.en !== group.he || group.enTags !== group.heTags || group.empty > 0
          || !group.structureMatches;
      }).length,
      unmarkedText: unmarked.length,
      unmarkedSamples: unmarked.slice(0, 3).map(function(node){
        return node.tagName.toLowerCase() + ':' + node.textContent.trim().slice(0, 40);
      })
    };
  }
  /* A report must never scroll sideways as a whole. A wide table or chart gets
     its OWN scroller; the page body does not. This is measured in each language
     because the RTL pass is where it actually breaks: a negative inline margin
     that centres a wide element in LTR can push it off the left edge in RTL. */
  function overflowAudit(){
    var d = document.documentElement;
    var over = d.scrollWidth - d.clientWidth;
    var culprits = [];
    if (over > 1) {
      culprits = [].slice.call(document.body.querySelectorAll('*')).filter(function(e){
        var r = e.getBoundingClientRect();
        return r.width > 0 && (r.right > d.clientWidth + 1 || r.left < -1);
      }).slice(0, 3).map(function(e){
        var r = e.getBoundingClientRect();
        return e.tagName.toLowerCase()
             + (e.className && typeof e.className === 'string' && e.className
                ? '.' + e.className.trim().split(/\s+/).join('.') : '')
             + '[' + Math.round(r.left) + '..' + Math.round(r.right) + ']';
      });
    }
    return { px: over, culprits: culprits };
  }
  function state(){
    var pre = document.querySelector('pre');
    var tech = document.querySelector('bdi.tech, .tech');
    var bodyStyle = getComputedStyle(document.body);
    return {
      tech: techAudit(),
      numeric: numericAudit(),
      sharedEvidence: sharedEvidenceAudit(),
      dir: document.documentElement.getAttribute('dir'),
      lang: document.documentElement.getAttribute('data-lang') || document.documentElement.getAttribute('lang'),
      /* Paired-sibling markup uses data-lang; panel markup uses lang= on the panel.
         Count either. The root element carries data-lang as switcher STATE, not as
         content, so exclude it — counting it produces a false "English present". */
      heCount: [].slice.call(document.querySelectorAll('[data-lang="he"], [lang="he"]'))
                 .filter(function(e){ return e !== document.documentElement; }).length,
      enCount: [].slice.call(document.querySelectorAll('[data-lang="en"], [lang="en"]'))
                 .filter(function(e){ return e !== document.documentElement; }).length,
      preDir: pre ? getComputedStyle(pre).direction : null,
      techDir: tech ? getComputedStyle(tech).direction : null,
      bodyBg: bodyStyle.backgroundColor,
      activePressed: targets().filter(function(e){ return e.getAttribute('aria-pressed') === 'true'; })
                              .map(langKey).join(','),
      visibleEn: contentNodes('en').filter(function(e){ return e.getClientRects().length; }).length,
      visibleHe: contentNodes('he').filter(function(e){ return e.getClientRects().length; }).length,
      pairing: pairingAudit(),
      overflow: overflowAudit(),
      geom: geom()
    };
  }
  function stored(){
    try { return { value: localStorage.getItem('report-lang'), error: null }; }
    catch (error) { return { value: null, error: String(error) }; }
  }
  var result = {
    initial: state(), initialStored: stored(), afterToggle: null,
    storedAfterToggle: null, afterReturn: null, storedAfterReturn: null,
    networkAttempts: []
  };
  var he = document.querySelector('[data-set-lang="he"], [data-language="he"], [href="#he"]');
  var en = document.querySelector('[data-set-lang="en"], [data-language="en"], [href="#en"]');
  if (he) {
    he.click();
    result.afterToggle = state();
    result.storedAfterToggle = stored();
  }
  if (en && location.search.indexOf('probe_leave=he') < 0) {
    en.click();
    result.afterReturn = state();
    result.storedAfterReturn = stored();
  }
  result.networkAttempts = (window.__REPORT_NETWORK_ATTEMPTS__ || []).slice();
  document.getElementById('__PROBE__').textContent = '<<<' + JSON.stringify(result) + '>>>';
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', runProbe, {once: true});
  } else {
    runProbe();
  }
})();
</script>
"""



class HarnessError(RuntimeError):
    """The browser probe could not produce trustworthy evidence."""

def instrument_report(source):
    source, substitutions = re.subn(
        r"(<head\b[^>]*>)",
        lambda match: match.group(1) + "\n" + NETWORK_GUARD,
        source,
        count=1,
        flags=re.I,
    )
    if substitutions != 1:
        raise HarnessError("report has no opening <head> tag")
    head, separator, tail = source.rpartition("</body>")
    if not separator:
        raise HarnessError("report has no closing </body> tag")
    return head + PROBE + "\n" + separator + tail


def find_chrome():
    for c in (shutil.which("chromium"), shutil.which("google-chrome")):
        if c and pathlib.Path(c).exists():
            return c
    return None


def run(chrome, url, profile):
    try:
        process = subprocess.Popen(
            [
                chrome,
                "--headless",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-default-apps",
                "--disable-gpu",
                "--disable-sync",
                "--host-resolver-rules=MAP * 0.0.0.0",
                "--metrics-recording-only",
                "--no-default-browser-check",
                "--no-first-run",
                "--proxy-server=http://127.0.0.1:9",
                "--proxy-bypass-list=<-loopback>",
                "--safebrowsing-disable-auto-update",
                f"--user-data-dir={profile}",
                "--window-size=1200,900",
                "--virtual-time-budget=3000",
                "--dump-dom",
                url,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as exc:
        raise HarnessError(f"could not execute Chrome: {exc}") from exc

    assert process.stdout is not None and process.stderr is not None
    stdout_fd, stderr_fd = process.stdout.fileno(), process.stderr.fileno()
    os.set_blocking(stdout_fd, False)
    os.set_blocking(stderr_fd, False)
    out = bytearray()
    err = bytearray()

    def signal_browser(sig):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass  # The group has already exited.
        except PermissionError:
            # Darwin can return EPERM for an unreaped leader that exited after
            # poll. Its exit status can lag by milliseconds. Ignore only that
            # bounded race; a live-child denial is still an error.
            deadline = time.monotonic() + 0.1
            while process.poll() is None:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.005)

    def stop_browser():
        if process.poll() is None:
            signal_browser(signal.SIGKILL)
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            pass

    deadline = time.monotonic() + 30
    marker_complete = False
    while time.monotonic() < deadline:
        for descriptor, buffer in ((stdout_fd, out), (stderr_fd, err)):
            try:
                chunk = os.read(descriptor, 65536)
            except BlockingIOError:
                chunk = b""
            if chunk:
                limit = (
                    MAX_BROWSER_STDOUT_BYTES
                    if buffer is out
                    else MAX_BROWSER_STDERR_BYTES
                )
                if len(buffer) + len(chunk) > limit:
                    stop_browser()
                    stream = "stdout" if buffer is out else "stderr"
                    raise HarnessError(
                        f"Chrome {stream} exceeded the {limit}-byte verifier limit"
                    )
                buffer.extend(chunk)
        marker_complete = (
            b"<<<" in out and b">>>" in out[out.find(b"<<<") + 3 :]
        ) or (
            b"&lt;&lt;&lt;" in out
            and b"&gt;&gt;&gt;" in out[out.find(b"&lt;&lt;&lt;") + 12 :]
        )
        if marker_complete or process.poll() is not None:
            break
        time.sleep(0.05)

    exited_naturally = process.poll() is not None
    if not exited_naturally:
        signal_browser(signal.SIGTERM)
    try:
        tail_out, tail_err = process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        signal_browser(signal.SIGKILL)
        tail_out, tail_err = process.communicate(timeout=5)
    tail_out = tail_out or b""
    tail_err = tail_err or b""
    if len(out) + len(tail_out) > MAX_BROWSER_STDOUT_BYTES:
        raise HarnessError("Chrome stdout exceeded the verifier limit during shutdown")
    if len(err) + len(tail_err) > MAX_BROWSER_STDERR_BYTES:
        raise HarnessError("Chrome stderr exceeded the verifier limit during shutdown")
    out.extend(tail_out)
    err.extend(tail_err)

    if exited_naturally and process.returncode != 0:
        detail = err.decode("utf-8", errors="replace").strip()[-1200:] or "no stderr"
        raise HarnessError(f"Chrome exited {process.returncode}: {detail}")
    if not marker_complete:
        detail = err.decode("utf-8", errors="replace").strip()[-1200:] or "no stderr"
        raise HarnessError(f"Chrome did not complete the probe within 30s: {detail}")

    output = out.decode("utf-8", errors="replace")
    m = re.search(r"(?:&lt;){3}(.*?)(?:&gt;){3}|<<<(.*?)>>>", output, re.S)
    if not m:
        raise HarnessError("Chrome completed without the probe marker")
    raw = m.group(1) or m.group(2)
    try:
        return json.loads(html_lib.unescape(raw))
    except json.JSONDecodeError as exc:
        raise HarnessError(f"probe returned invalid JSON: {exc}") from exc
