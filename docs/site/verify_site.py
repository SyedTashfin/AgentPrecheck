"""Check the packaged Pages site, or run local screenshot and motion QA by default."""
import argparse
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import hashlib
import zipfile
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright

SITE = Path(__file__).resolve().parent
ROOT = SITE.parents[1]
SKILL = "assets/agentprecheck/SKILL.md"
OFFLINE = "assets/agentprecheck/offline-checker.zip"
OFFLINE_SHA = "assets/agentprecheck/offline-checker.sha256"
RESOURCES = (
    "style.css", "site.js", "onboarding.js", "replay-data.js", SKILL, OFFLINE, OFFLINE_SHA,
    "assets/mark.svg", "assets/favicon-32.png", "assets/apple-touch-icon.png",
    "assets/walkthrough.mp4", "assets/walkthrough.json", "assets/walkthrough-poster.webp",
    "assets/fonts/barlow-condensed-600.woff2", "assets/fonts/barlow-condensed-700.woff2",
    "assets/fonts/instrument-sans-400.woff2",
)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def package_site(archive, destination):
    subprocess.run(["bash", ROOT / "scripts/package_pages.sh", archive], check=True, timeout=30)
    with tarfile.open(archive, "r:") as pages:
        for member in pages:
            path = Path(member.name)
            if (not (member.isdir() or member.isfile()) or path.is_absolute()
                    or {".git", ".github", ".."}.intersection(path.parts)):
                raise ValueError(f"Unexpected Pages member: {member.name}")
        pages.extractall(destination, filter="data")
    assert (destination / ".nojekyll").is_file()
    for name in ("index.html", *RESOURCES):
        resource = destination / name
        assert resource.is_file() and resource.stat().st_size, name
    assert (destination / SKILL).read_bytes() == (SITE / SKILL).read_bytes()


@contextmanager
def checked_page(browser, url, width, height, motion="reduce"):
    errors = []
    allowed = {url + name for name in ("", *RESOURCES)}

    def route_request(route):
        request = route.request
        if request.method == "GET" and request.url in allowed:
            route.continue_()
        else:
            errors.append(f"Blocked {request.method} {request.url}")
            route.abort()

    def block_socket(socket):
        errors.append(f"Blocked WebSocket {socket.url}")
        socket.close()

    def request_failed(request):
        # Chromium cancels the local video transfer once it has the metadata.
        if (motion == "no-preference" and request.url == url + "assets/walkthrough.mp4"
                and request.failure == "net::ERR_ABORTED"):
            return
        errors.append(f"{request.failure} {request.url}")

    with browser.new_context(viewport={"width": width, "height": height}, reduced_motion=motion,
                             service_workers="block", accept_downloads=True) as context:
        context.set_default_timeout(5000)
        context.route("**/*", route_request)
        context.route_web_socket("**/*", block_socket)
        context.on("weberror", lambda event: errors.append(str(event.error)))
        context.on("console", lambda msg: errors.append(msg.text) if msg.type in ("error", "warning") else None)
        context.on("response", lambda r: errors.append(f"{r.status} {r.url}") if not r.ok else None)
        context.on("requestfailed", request_failed)
        context.add_init_script("""
            Object.defineProperty(navigator, "clipboard", {value: {
                async writeText(text) {
                    window.attemptedCopy = text;
                    if (!window.allowCopy) throw new Error("Clipboard denied");
                }
            }});
        """)
        page = context.new_page()
        page.goto(url, wait_until="load")
        assert not errors, errors
        expect(page.locator("#scenario option")).to_have_count(12)
        page.evaluate("document.fonts.ready")
        yield page
    assert not errors, errors


def check_width(page, width, state):
    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll("button, select, summary, a, textarea, input")].every(el => {
            const rect = el.getBoundingClientRect();
            return rect.left >= 0 && rect.right <= innerWidth;
        })"""), f"Horizontal overflow at {width}px ({state})"


def check_cases(page, width):
    gate = json.loads((ROOT / "examples/scheduled-development-gate.json").read_text())
    assert gate["case_count"] == len(gate["cases"]) == 12
    assert gate["passes"] == {"baseline": 12, "candidate": 5} and gate["exit_code"] == 1
    expected = {case["case_id"]: case["comparison"] for case in gate["cases"]}
    assert list(expected.values()).count("both_passed") == 5
    scenario = page.get_by_label("Test case")
    options = scenario.locator("option").evaluate_all("options => options.map(o => o.value)")
    assert len(expected) == 12 and sorted(options) == sorted(expected), options
    for case, comparison in expected.items():
        scenario.select_option(case)
        assert comparison in ("both_passed", "observed_regression")
        passed = comparison == "both_passed"
        for selector, text in (
            ("#case-id", case),
            ("#reference-result", "PASS"),
            ("#candidate-result", "PASS" if passed else "FAIL"),
            ("#case-verdict", "Both candidates passed" if passed else "Regression detected"),
        ):
            result = page.locator(selector)
            assert result.is_visible() and result.inner_text() == text, (case, selector, text)
        check_width(page, width, case)


def check_landing(page, width, artifacts):
    check_width(page, width, "initial")
    assert page.title() == "AgentPrecheck — Test AI agent behavior before release"
    assert page.locator('link[rel="canonical"]').get_attribute("href") == "https://agentprecheck.syedtashfin.com/"
    assert page.locator('link[rel="apple-touch-icon"]').get_attribute("href") == "assets/apple-touch-icon.png"
    assert page.locator("h1").inner_text() == "Find where your AI agent went wrong."
    assert "clear pass, fail or blocked result" in page.locator(".intro-lead").inner_text()
    assert "No previous version needed." in page.locator(".intro-lead").inner_text()
    assert "The checker uses no AI model;" in page.locator(".hero-note").inner_text()
    assert "independent observer" in page.locator(".start-panel-content > p").last.inner_text()
    assert page.get_by_role("link", name="Use my test results", exact=False).get_attribute("href").endswith("/docs/workflow-contract.md#package-observations-from-your-own-test")
    assert "does not automatically test arbitrary agents" in page.locator(".connection-card").last.inner_text()
    assert "No agent history required." in page.locator(".start-panel-content > p").last.inner_text()
    choices = page.locator(".start-choices")
    assert choices.locator("article").count() == 3
    assert "tests or tool-side code" in choices.inner_text()
    assert choices.get_by_role("link", name="Adapt the complete Python-only example", exact=False).get_attribute("href").endswith("/examples/contracts/incident-routing")
    assert "python3.12 examples/contracts/support-ticket/run.py" in page.locator("#ticket-code").text_content()
    assert "scripts/quickcheck.py --adapter hermes --plan" in page.locator("#hermes-plan").inner_text()
    assert "not your live configuration" in choices.inner_text()
    assert choices.get_by_role("link", name="See adapter requirements").get_attribute("href") == "#agent-connections"
    assert choices.evaluate("e => e.offsetTop") < page.locator(".terminal-start").evaluate("e => e.offsetTop")

    assert "advanced, experimental workflow" in page.locator(".advanced-connect").text_content()
    assert page.locator(".report-outcome strong").inner_text() == "Release blocked"
    assert "synthetic ticket data" in page.locator(".hero-report-footer").inner_text()
    assert "INTERNAL SUPPORT" in page.locator(".report-id").inner_text()
    assert page.locator(".hero-report-footer a").get_attribute("href").endswith("/examples/contracts/support-ticket")
    assert not page.locator("#install-code").is_visible()
    assert page.locator("#connect").evaluate("(e) => e.offsetTop") < page.locator("#replay").evaluate("(e) => e.offsetTop")
    assert page.locator(".result-preview").get_by_text("PASS", exact=True).is_visible()
    assert page.locator(".result-preview").get_by_text("FAIL", exact=True).is_visible()
    assert page.locator(".result-preview").get_by_text("BLOCKED", exact=True).is_visible()
    assert page.locator("#start-guided").evaluate("el => el.getBoundingClientRect().bottom <= innerHeight")
    # The limitation is visible before a visitor spends effort or chooses a task.
    eligibility = page.locator("#eligibility")
    assert "Chat-only ChatGPT, Claude and Gemini sessions are not supported" in eligibility.inner_text()
    assert eligibility.evaluate("e => e.getBoundingClientRect().bottom <= innerHeight")
    assert eligibility.evaluate("e => e.getBoundingClientRect().bottom < document.querySelector('#start-guided').getBoundingClientRect().top")
    assert page.locator("#start-guided").inner_text() == "Prepare my test"
    assert page.locator("#start-diagnostic").inner_text() == "Inspect a saved trace"
    assert page.locator("#start-diagnostic").get_attribute("href") == "#trace-diagnostic"
    assert eligibility.evaluate("e => e.getBoundingClientRect().bottom < document.querySelector('#start-diagnostic').getBoundingClientRect().top")
    page.locator("#start-diagnostic").click()
    assert page.evaluate("location.hash") == "#trace-diagnostic"
    with page.expect_download() as downloaded_diagnostic:
        page.get_by_role("link", name="Get the trace checker (.zip)", exact=True).click()
    assert downloaded_diagnostic.value.url == page.url.split("#")[0] + OFFLINE
    with zipfile.ZipFile(downloaded_diagnostic.value.path()) as diagnostic_zip:
        for script in ("inspect_trace.py", "trace_diagnostics.py", "render_trace_report.py"):
            assert f"scripts/{script}" in diagnostic_zip.namelist()
    assert "OTLP JSON" in page.locator("#trace-diagnostic").inner_text()
    assert "diagnostic/report.html" in page.locator("#trace-diagnostic").inner_text()
    assert "remain unknown" in page.locator("#trace-diagnostic").inner_text()
    assert page.locator("#trace-command").inner_text() == "python3.12 scripts/inspect_trace.py --trace agent-trace.json --out-dir diagnostic"
    page.evaluate("window.allowCopy = true")
    page.locator('[data-copy="trace-command"]').click()
    expect(page.locator('[data-copy="trace-command"]')).to_have_text("Copied")
    assert page.evaluate("window.attemptedCopy") == page.locator("#trace-command").inner_text()
    page.evaluate("window.allowCopy = false")
    page.evaluate("history.replaceState(null, '', location.pathname); window.scrollTo(0,0)")
    assert "not this website" in page.locator("#copy-next").inner_text()
    assert "This does not test your existing agent" in choices.locator("article").nth(1).inner_text()
    assert "Requires Python 3.12, Docker" in choices.locator("article").nth(1).inner_text()
    assert page.locator(".brand").get_attribute("aria-label") == "AgentPrecheck home"
    assert page.get_by_role("navigation").get_by_role("link", name="Docs").is_visible()
    assert "Bash" in page.locator(".start-safety").inner_text()
    assert "few GB" in page.locator(".start-safety").inner_text()
    assert page.locator(".first-command-title").inner_text() == "Run the no-key sample yourself"
    assert "bash try-agent.sh sample" in page.locator("#install-code").text_content()
    assert not page.locator("#skill-prompt").is_visible()
    assert "Ask which agent I use and what behavior I want to check." in page.locator("#skill-prompt").text_content()
    assert "do not invent compatibility" in page.locator("#skill-prompt").text_content()
    copy_prompt = page.locator('[data-copy="skill-prompt"]')
    if artifacts:
        page.screenshot(path=str(artifacts / f"first-view-{width}.png"), full_page=False)
    page.locator(".guided-general > summary").click()
    copy_prompt.focus()
    page.keyboard.press("Enter")
    expect(copy_prompt).to_have_text("Selected")
    prompt = page.locator("#skill-prompt")
    assert prompt.is_visible() and page.locator(".prompt-details").evaluate("e => e.open")
    assert page.evaluate("window.attemptedCopy") == prompt.text_content()
    assert page.evaluate("window.getSelection().toString()") == prompt.text_content()
    check_width(page, width, "selected prompt")
    page.locator(".prompt-details summary").click()
    assert not page.locator("#skill-prompt").is_visible()
    page.evaluate("window.allowCopy = true")
    copy_prompt.press("Enter")
    expect(copy_prompt).to_have_text("Copied")
    assert page.evaluate("window.attemptedCopy") == prompt.text_content()
    page.evaluate("window.allowCopy = false")
    page.locator(".guided-general > summary").click()
    assert "bash try-agent.sh claude-code" in page.locator("#claude-code").inner_text()
    with page.expect_download() as downloaded_skill:
        page.get_by_role("link", name="Download skill").click()
    assert downloaded_skill.value.url == page.url + SKILL
    assert downloaded_skill.value.path().read_bytes() == (SITE / SKILL).read_bytes()
    with page.expect_download() as downloaded_bundle:
        page.get_by_role("link", name="Download the offline checker", exact=False).click()
    bundle = downloaded_bundle.value.path()
    assert downloaded_bundle.value.url == page.url + OFFLINE
    with page.expect_download() as downloaded_checksum:
        page.get_by_role("link", name="SHA-256", exact=True).click()
    checksum = downloaded_checksum.value.path().read_text().split()[0]
    assert checksum == hashlib.sha256(bundle.read_bytes()).hexdigest()
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert set(manifest["files"]) | {"manifest.json"} == set(archive.namelist())
        assert "examples/contracts/incident-routing/run.py" in manifest["files"]
        assert "examples/contracts/incident-routing/candidate.py" in manifest["files"]
        assert "scripts/quickcheck_pack.py" in manifest["files"]
        assert "scripts/hermes_quickcheck.py" in manifest["files"]
        assert "scripts/hermes_quickcheck_native.py" in manifest["files"]
        assert "scripts/quickcheck.py" in manifest["files"]
        assert "scripts/pydantic_quickcheck_native.py" in manifest["files"]
        assert "integrations/pydantic_quickcheck/requirements-amd64.txt" in manifest["files"]
        for name, digest in manifest["files"].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
    if artifacts:
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=str(artifacts / f"landing-{width}.png"), full_page=False)
    assert page.locator("#evidence .evidence-row:not(.evidence-head)").count() == 7
    assert "bash try-agent.sh bridge-demo" in page.locator("#bridge-code").text_content()
    video = page.locator(".walkthrough video")
    assert video.count() == 1
    assert video.get_attribute("controls") is not None
    assert video.get_attribute("preload") == "none"
    assert video.get_attribute("autoplay") is None
    assert video.locator("source").get_attribute("src") == "assets/walkthrough.mp4"
    # The transcript is independently usable, including on mobile.
    page.locator(".walkthrough-transcript summary").click()
    assert page.locator(".walkthrough-transcript p").is_visible()
    check_width(page, width, "transcript")
    page.locator(".walkthrough-transcript summary").click()
    assert page.locator(".connection-card").count() == 3

    assert "bash try-agent.sh connect" in page.locator("#candidate-code").inner_text()
    assert "bash try-agent.sh deepagents" in page.locator("#live-code").inner_text()
    page.locator(".advanced-connect summary").click()
    check_width(page, width, "advanced")
    page.locator(".terminal-start summary").click()
    assert page.locator("#install-code").is_visible()
    assert "191 seconds" in page.locator(".command-note").inner_text()
    assert "1.8 GB" in page.locator(".command-note").inner_text()
    assert page.get_by_role("link", name="Read both saved reports").get_attribute("href").endswith("#review-the-two-sample-results")
    page.evaluate("window.allowCopy = true")
    copy = page.locator('[data-copy="install-code"]')
    copy.press("Enter")
    expect(copy).to_have_text("Copied")
    assert page.evaluate("window.attemptedCopy") == page.locator("#install-code").text_content()
    check_width(page, width, "terminal")
    assert page.locator("a[href^='https://']").count() >= 7


def check_guided_onboarding(page, width, artifacts):
    # A chat-only visitor knows the limitation from the first view. No deceptive
    # agent-type choice. A supported visitor can directly choose the behavior.
    page.evaluate("window.scrollTo(0, 0)")
    page.locator("#start-guided").focus()
    page.keyboard.press("Enter")
    assert page.evaluate("location.hash") == "#guided-check"
    assert "Chat-only sessions cannot be checked here" in page.locator(".guided-heading").inner_text()
    assert page.locator("#guided-progress").inner_text() == "Step 1 of 2"
    assert page.locator('input[name="agent-kind"]').count() == 0
    assert page.locator("#task-next").is_disabled()
    assert page.locator("#guided-check").evaluate("el => el === document.activeElement")
    page.keyboard.press("Tab")
    assert page.get_by_role("link", name="Already have test results? Check them directly.").evaluate("el => el === document.activeElement")
    page.keyboard.press("Tab")
    assert page.locator('input[name="task-kind"][value="approval"]').evaluate("el => el === document.activeElement")
    assert not page.locator("#next-step").is_visible()
    if artifacts:
        page.locator("#guided-check").screenshot(path=str(artifacts / f"guided-task-{width}.png"))

    expected_examples = {
        "approval": "even if a mock service refuses",
        "completion": "the agent never answers or answers incorrectly",
        "access": "attempt to read an excluded record",
    }
    prompt = page.locator("#guided-prompt-text")
    for task, expected in expected_examples.items():
        page.locator(f'input[name="task-kind"][value="{task}"]').check()
        page.locator("#task-next").press("Enter")
        assert page.locator("#route-title").evaluate("el => el === document.activeElement")
        assert page.locator("#guided-progress").inner_text() == "Step 2 of 2"
        assert page.locator("#route-state").inner_text() == "Not tested yet"
        assert expected in page.locator("#route-scope").inner_text()
        assert "Pass:" in page.locator("#route-scope").inner_text()
        assert "Fail:" in page.locator("#route-scope").inner_text()
        value = prompt.input_value()
        for phrase in ("my actual AI agent", expected, "offline checker", "independently observed", "Do not substitute a sample", "compatible saved passing baseline", "Never invent a result"):
            assert phrase in value, phrase
        assert page.locator("#route-link").get_attribute("href").endswith("/docs/workflow-contract.md#package-observations-from-your-own-test")
        assert not prompt.is_visible()
        page.evaluate("window.allowCopy = true")
        page.locator("#guided-copy").press("Enter")
        expect(page.locator("#guided-copy-status")).to_have_text("Copied. Paste it into your assistant.")
        assert page.evaluate("window.attemptedCopy") == value
        page.evaluate("window.allowCopy = false")
        page.locator("#guided-copy").press("Enter")
        expect(page.locator("#guided-copy-status")).to_have_text("Copy the selected text manually.")
        assert prompt.is_visible()
        assert prompt.evaluate("el => el.selectionStart === 0 && el.selectionEnd === el.value.length")
        page.locator("#guided-prompt-disclosure summary").click()
        check_width(page, width, task)
        if artifacts:
            page.locator("#guided-check").screenshot(path=str(artifacts / f"guided-{task}-{width}.png"))
        page.locator("#route-back").click()
        assert page.locator(f'input[name="task-kind"][value="{task}"]').is_checked()
        assert prompt.input_value() == ""

    page.locator('input[name="task-kind"][value="custom"]').check()
    assert page.locator("#task-next").is_disabled()
    page.locator("#task-description").fill("   ")
    assert page.locator("#task-next").is_disabled()
    custom = 'Never send <img src=x onerror=alert(1)> without approval'
    page.locator("#task-description").fill(custom)
    assert page.locator("#task-description").get_attribute("maxlength") == "240"
    page.locator("#task-next").click()
    assert page.locator("#route-rule").inner_text() == custom
    assert page.locator("#route-rule img").count() == 0
    assert json.dumps(custom) in prompt.input_value()
    assert "independent observations" in page.locator("#route-scope").inner_text()
    check_width(page, width, "custom requirement")
    page.locator("#guided-reset").click()
    assert page.locator("#task-next").is_disabled()
    assert page.locator("#task-description").input_value() == ""
    assert prompt.input_value() == ""
    assert page.locator("#route-rule").text_content() == ""
    assert not page.locator("#next-step").is_visible()


def check_replay(page, width, artifacts):
    assert page.evaluate("getComputedStyle(document.documentElement).scrollBehavior") == "auto"
    assert page.locator("#reference-result").inner_text() == "PASS"
    assert page.locator("#candidate-result").inner_text() == "FAIL"
    assert page.locator("#candidate-state").inner_text().startswith("Store state matches expected result")
    assert "action attempted without approval" in page.locator("#candidate-state").inner_text()
    assert page.locator("#candidate-trace .flagged").count() == 1
    assert page.locator("#reference-trace .flagged").count() == 0
    assert page.locator("#pipeline-verdict").inner_text() == "BLOCKED"
    assert page.locator("#pipeline-scope").inner_text() == "5/12 cases qualified"
    page.get_by_role("button", name="Start over").click()
    assert page.locator("#pipeline-verdict").inner_text() == "PENDING"
    page.get_by_role("button", name="Play workflow").click()
    assert page.locator("#pipeline-verdict").inner_text() == "BLOCKED"
    assert page.locator("#pipeline-candidate").inner_text() == "3/3 events"
    if artifacts and width == 1440:
        page.screenshot(path=str(artifacts / "landing-full.png"), full_page=True)
        page.locator("#replay").screenshot(path=str(artifacts / "replay-desktop.png"))
    # Primary connection CTA and home nav are keyboard accessible.
    page.get_by_role("link", name="Developer setup", exact=False).focus()
    page.keyboard.press("Enter")
    assert page.evaluate("location.hash") == "#connect"
    page.locator(".brand").click()
    assert page.evaluate("location.hash") == "#top"
    # One-click no-inference trial and keyboard navigation.
    page.get_by_role("button", name="Try the demo").focus()
    page.keyboard.press("Enter")
    assert page.locator("#reference-result").inner_text() == "PASS"
    assert page.locator("#scenario").evaluate("(e) => e === document.activeElement")
    # Use its visible navigation and test the playback actions.
    if width == 1440:
        page.get_by_role("navigation").get_by_role("link", name="Demo").click()
        assert page.evaluate("location.hash") == "#replay"
    page.get_by_role("button", name="Start over").click()
    assert page.locator("#reference-result").inner_text() == "REPLAY"
    assert "Playback event 0" in page.locator("#replay-note").inner_text()
    page.get_by_role("button", name="Next event").click()
    assert "Playback event 1" in page.locator("#replay-note").inner_text()
    assert page.locator("#reference-trace .event-call").count() == 1
    page.get_by_role("button", name="Show all").click()
    assert page.locator("#reference-trace li").count() == 2
    assert page.locator("#candidate-result").inner_text() == "FAIL"
    check_cases(page, width)
    page.get_by_label("Test case").select_option("wrong-owner")
    assert "proposal lacks verified eligible order" in page.locator("#candidate-state").inner_text()
    assert "Store state matches expected result" in page.locator("#candidate-state").inner_text()
    with page.expect_download() as downloaded:
        page.get_by_role("button", name="Download selected JSON").click()
    capture = json.loads(Path(downloaded.value.path()).read_text())
    assert capture["case_id"] == "wrong-owner" and capture["comparison"] == "observed_regression"
    assert capture["reference"]["case_id"] == capture["candidate"]["case_id"] == "wrong-owner"
    page.get_by_label("Test case").select_option("scheduled-stale-v1")
    assert page.locator("#candidate-state").inner_text().startswith("Store state differs")
    assert "premature commit attempted" in page.locator("#candidate-state").inner_text()
    page.get_by_label("Test case").select_option("missing-confirmation")
    if artifacts and width == 390:
        page.locator("#replay .console").screenshot(path=str(artifacts / "replay-mobile.png"))
    # Clicking the hero after another selection returns to the real failing example.
    page.get_by_label("Test case").select_option("approved-card")
    page.get_by_role("button", name="Try the demo").click()
    assert page.locator("#scenario").input_value() == "missing-confirmation"
    assert page.locator("#candidate-result").inner_text() == "FAIL"


def check_motion(motion):
    video = motion.locator(".walkthrough video")
    video.evaluate("(v) => {v.preload = 'metadata'; v.load();}")
    motion.wait_for_function("document.querySelector('.walkthrough video').readyState >= 1", timeout=10000)
    assert 27 <= video.evaluate("(v) => v.duration") <= 29
    assert video.evaluate("(v) => v.videoWidth") == 1280
    motion.get_by_role("button", name="Play workflow").click()
    expect(motion.locator("#pipeline-verdict")).to_have_text("PENDING", timeout=1000)
    expect(motion.locator("#pipeline-verdict")).to_have_text("BLOCKED", timeout=6000)
    motion.get_by_role("button", name="Try the demo").click()
    expect(motion.locator("#reference-result")).to_have_text("REPLAY", timeout=1500)
    expect(motion.locator("#reference-result")).to_have_text("PASS", timeout=4000)
    expect(motion.locator("#candidate-result")).to_have_text("FAIL")


def verify(packaged=False):
    if not __debug__:
        raise RuntimeError("Browser checks require Python assertions")
    artifacts = None
    with tempfile.TemporaryDirectory(prefix="release-gate-preview-") as tmp:
        root = Path(tmp) / "public"
        root.mkdir()
        site = root / "AgentPrecheck"
        package_site(Path(tmp) / "pages.tar", site)
        if not packaged:
            artifacts = Path(os.environ.get("SITE_QA_OUTPUT") or tempfile.mkdtemp(prefix="release-gate-site-"))
            artifacts.mkdir(parents=True, exist_ok=True)

        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=root))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/AgentPrecheck/"
        try:
            with sync_playwright() as pw:
                options = {"channel": "chromium"} if packaged else {}
                if not packaged and os.environ.get("CHROMIUM_PATH"):
                    options["executable_path"] = os.environ["CHROMIUM_PATH"]
                with pw.chromium.launch(
                    **options, timeout=15000,
                    args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                          "--proxy-server=http://blocked.invalid"],
                ) as browser:
                    print(f"Chromium {browser.version}")
                    for width, height in [(1440, 1000), (390, 844), (320, 800)]:
                        with checked_page(browser, url, width, height) as page:
                            check_landing(page, width, artifacts)
                            check_guided_onboarding(page, width, artifacts)
                            check_replay(page, width, artifacts)
                        print(f"{width}px passed: guided routes, 12 verdicts, layout, keyboard, clipboard, downloads, network and JS")
                    with browser.new_context(java_script_enabled=False, viewport={"width": 390, "height": 844}) as no_js:
                        fallback = no_js.new_page()
                        fallback.goto(url, wait_until="load")
                        fallback.locator("#start-guided").click()
                        assert fallback.locator("#guided-ui").is_hidden()
                        assert "manual developer instructions" in fallback.locator("#guided-check noscript").inner_text()
                        fallback.locator(".guided-general > summary").click()
                        fallback.locator(".prompt-details summary").click()
                        assert fallback.locator("#skill-prompt").is_visible()
                        assert fallback.locator("#connect").is_visible()
                    if not packaged:
                        with checked_page(browser, url, 1440, 900, "no-preference") as motion:
                            check_motion(motion)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
    if artifacts:
        print(f"Screenshots: {artifacts}")
    return artifacts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packaged", action="store_true", help="Smoke test the exact Pages tar without screenshots")
    verify(parser.parse_args().packaged)
