"""Compare the tables and examples of the pages with the source files.

Reads the sources as text or as an AST and imports only the standard library.
Exits 1 on a difference.
"""
import ast
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "ovos_persona"
LOCALE = PACKAGE / "locale"
INIT = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
MEMORY = (PACKAGE / "memory.py").read_text(encoding="utf-8")
SOLVERS = (PACKAGE / "solvers.py").read_text(encoding="utf-8")
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
# no settled specification: the tables leave these out, and the page names them
UNDOCUMENTED = {"ovos.persona.register", "ovos.persona.deregister"}

errors = []


def page(name):
    return (ROOT / name).read_text(encoding="utf-8")


def check(label, ok, detail=""):
    if not ok:
        errors.append(f"{label}: {detail}")


def table(name, header):
    """The rows of the table of ``name`` with the header cells ``header``."""
    lines = page(name).splitlines()
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells == header:
            rows = []
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                rows.append([c.strip() for c in row.strip().strip("|").split("|")])
            return rows
    errors.append(f"{name}: no table {header}")
    return []


def code(cell):
    return cell.strip("`")


def config_keys():
    documented = {code(r[0]): r[1] for r in table("README.md", ["Key", "Default", "Effect"])}
    read = set(re.findall(r"config\.get\([\"'](\w+)[\"']", INIT))
    read -= {"handlers", "solvers", "memory_module"}
    check("config keys", set(documented) == read, f"page {sorted(documented)}, code {sorted(read)}")
    confidence = re.search(r"get\([\"']min_intent_confidence[\"'], ([\d.]+)\)", INIT)
    expected = {"min_intent_confidence": f"`{confidence[1]}`", "handle_fallback": "`false`",
                "ignore_plugin_personas": "`false`", "persona_blacklist": "`[]`"}
    for key, value in expected.items():
        check(f"default of {key}", documented.get(key) == value, f"{documented.get(key)} != {value}")
    check("default of personas_path", documented.get("personas_path", "").endswith("/ovos_persona`")
          and 'get_xdg_config_save_path("ovos_persona")' in INIT)
    check("default of intent_cache", documented.get("intent_cache", "").endswith("/intent_cache`")
          and "/intent_cache" in INIT)
    print(f"config keys compared: {len(documented)}")


def memory_keys():
    rows = table("docs/memory.md", ["Key", "Default", "Effect"])
    documented = {code(r[0]): code(r[1]) for r in rows}
    max_history = re.search(r"get\(\"max_history\", (\d+)\)", MEMORY)[1]
    check("memory keys", documented == {"max_history": max_history, "system_prompt": '""'}, str(documented))
    print(f"memory keys compared: {len(documented)}")


def entry_points():
    rows = table("docs/persona-service.md", ["Group", "Name", "Object"])
    documented = {(code(g), code(n), code(o)) for g, n, o in rows}
    real = {(group, name, target) for group, points in PROJECT["entry-points"].items()
            for name, target in points.items()}
    check("entry points", documented == real, f"page {documented}, pyproject {real}")
    default = re.search(r"get\(\"memory_module\", \"([\w-]+)\"\)", INIT)[1]
    check("default memory", default in page("docs/defining-personas.md") and default in page("docs/memory.md"),
          default)
    print(f"entry points compared: {len(real)}")


def bus_messages():
    handled = set(re.findall(r"(?:add_event|bus\.on)\(['\"]([\w.:]+)['\"]", INIT)) - UNDOCUMENTED
    documented = {code(r[0]) for r in table("docs/persona-service.md", ["Message", "Payload", "Effect"])}
    check("handled messages", documented == handled, f"page {sorted(documented)}, code {sorted(handled)}")
    for message in sorted(UNDOCUMENTED):
        check("named message", f"`{message}`" in page("docs/persona-service.md"), message)
    emitted = set(re.findall(r"(?:reply|forward)\(\"(ovos\.persona\.[\w.]+)\"", INIT))
    emitted = {m for m in emitted if not m.startswith(tuple(f"{u}." for u in UNDOCUMENTED))}
    sent = {code(r[0]) for r in table("docs/persona-service.md", ["Message", "Payload"])}
    check("sent messages", sent == emitted, f"page {sorted(sent)}, code {sorted(emitted)}")
    dialogs = set(re.findall(r"speak_dialog\(\"(\w+)\"", INIT))
    listed = {code(r[0]) for r in table("docs/persona-service.md", ["Dialog", "When"])}
    check("dialogs", listed == dialogs, f"page {sorted(listed)}, code {sorted(dialogs)}")
    print(f"messages compared: {len(handled)} handled, {len(emitted)} sent, {len(dialogs)} dialogs")


def expand(template):
    """Every sentence of an intent or vocabulary template."""
    group = re.search(r"\(([^()\[\]]*)\)|\[([^()\[\]]*)\]", template)
    if not group:
        return {" ".join(template.split())}
    options = group[1].split("|") if group[1] is not None else [*group[2].split("|"), ""]
    out = set()
    for option in options:
        out |= expand(template[:group.start()] + option + template[group.end():])
    return out


def sentences(lang, name):
    out = set()
    for line in (LOCALE / lang / name).read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            out |= {s.lower().rstrip("?") for s in expand(line)}
    return out


def matches(lang, name, sentence):
    for template in sentences(lang, name):
        pattern = re.sub(r"\\\{\w+\\\}", ".+", re.escape(template))
        if re.fullmatch(pattern, sentence.lower().rstrip("?")):
            return True
    return False


def voice_commands():
    rows = table("docs/voice-commands.md", ["Intent file", "English example", "Match", "Session"])
    for row in rows:
        name, sentence = code(row[0]), row[1].strip('"')
        check("English example", matches("en-US", name, sentence), f"{sentence!r} not in {name}")
    intents = set(re.findall(r'"(\w+\.intent)"', INIT))
    check("intent files", {code(r[0]) for r in rows} == intents | {"Release.voc"}, str(intents))

    readme = {"What personas are available": ("list_personas.intent", "list_personas.dialog"),
              "Connect me to Remote Llama": ("summon.intent", "activated_persona.dialog"),
              "Which persona is active": ("active_persona.intent", "active_persona.dialog"),
              "Ask Remote Llama about the speed of light": ("ask.intent", None),
              "Deactivate the chatbot": ("Release.voc", "release_persona.dialog")}
    said = table("README.md", ["You say", "Result", "It answers"])
    check("README sentences", {r[0].strip('"') for r in said} == set(readme),
          str([r[0] for r in said]))
    for row in said:
        sentence = row[0].strip('"')
        if sentence not in readme:
            continue
        intent, dialog = readme[sentence]
        check("README sentence", matches("en-US", intent, sentence), f"{sentence!r} not in {intent}")
        if dialog:
            answer = re.search(r'"([^"]+)"', row[2])[1].replace("Remote Llama", "{persona}")
            lines = (LOCALE / "en-US" / dialog).read_text(encoding="utf-8").splitlines()
            check("README answer", answer in [line.strip() for line in lines], f"{answer!r} not in {dialog}")
    print(f"voice commands compared: {len(rows)} intent rows, {len(said)} README rows")


def languages():
    rows = table("docs/voice-commands.md", ["Language", "Directory", "Voice commands", "Example"])
    full = {p.name for p in (LOCALE / "en-US").iterdir()}
    leaders = ["pt-PT", "pt-BR", "es-CO", "fr-FR", "it-IT", "de-DE", "nl-NL", "da-DK", "kab", "hi-IN",
               "bn-IN", "mwr"]
    check("leader order", [r[0] for r in rows][:len(leaders)] == leaders, str([r[0] for r in rows]))
    regional = {p.name for p in LOCALE.iterdir() if "-" in p.name}
    check("regional directories", regional <= {r[0] for r in rows},
          str(sorted(regional - {r[0] for r in rows})))
    for lang, directory, support, example in (r[:4] for r in rows):
        path = LOCALE / code(directory)
        if directory == "none":
            check(f"{lang} directory", not (LOCALE / lang).exists(), "a directory exists")
            continue
        check(f"{lang} directory", path.is_dir(), "missing")
        files = {p.name for p in path.iterdir()}
        check(f"{lang} support", support.startswith("not supported") == (files == {"persona_error.dialog"}),
              support)
        if support.startswith(("all", "summon")):
            check(f"{lang} files", files == full, str(sorted(full - files)))
        if "name of the dialog file" in support:
            answers = {"active_persona.dialog", "no_active_persona.dialog", "release_persona.dialog"}
            check(f"{lang} answers", answers <= full - files, str(sorted(answers & files)))
        if example:
            sentence = example.strip('"')
            check(f"{lang} example", any(matches(path.name, f, sentence) for f in files
                                         if f.endswith(".intent")), repr(sentence))
    ask = [line for line in (LOCALE / "nl-NL" / "ask.intent").read_text(encoding="utf-8").splitlines()
           if line.strip()]
    broken = sum("{utterance}" not in line for line in ask)
    check("nl-NL ask", f"all, but {broken} of the {len(ask)} `ask`" in page("docs/voice-commands.md"),
          f"{broken} of {len(ask)}")
    skipped = re.search(r"lang in \[\"([\w-]+)\", \"([\w-]+)\"\]", INIT).groups()
    check("skipped languages", [r[0] for r in rows if r[2].startswith("summon")] == list(skipped), str(skipped))
    print(f"languages compared: {len(rows)}")


def handler_groups():
    finders = re.findall(r"\*\*find_(\w+)_plugins\(\)", SOLVERS)
    groups = {"question_solver": "opm.solver.question", "chat_solver": "opm.solver.chat",
              "qa_indexer": "opm.agents.retrieval.qa", "document_indexer": "opm.agents.retrieval.documents",
              "retrieval": "opm.agents.retrieval", "chat": "opm.agents.chat",
              "multimodal_chat": "opm.agents.chat.multimodal"}
    real = {groups.get(f, f) for f in finders}
    for name in ("docs/defining-personas.md", "docs/solvers.md"):
        header = (["Entry point group", "Example", "What it does"] if "defining" in name else
                  ["Entry point group", "Base class", "The plugin gets", "Method that the service calls"])
        documented = {code(r[0]) for r in table(name, header)}
        check(f"handler groups in {name}", documented == real, f"page {sorted(documented)}, code {sorted(real)}")
    priority = re.search(r"_DEFAULT_PRIORITY = (\d+)", SOLVERS)[1]
    check("default priority", f"sorts as {priority}." in page("docs/solvers.md"), priority)
    print(f"handler groups compared: {len(real)}")


def limits():
    markup = (PACKAGE / "markup.py").read_text(encoding="utf-8")
    chars = re.search(r"_MAX_HELD_CHARS = (\d+)", markup)[1]
    pieces = re.search(r"_MAX_HELD_PIECES = (\d+)", markup)[1]
    check("markup limits", f"at most {pieces} pieces or {chars} characters" in page("docs/persona-service.md"),
          f"{pieces} pieces, {chars} characters")
    score = re.search(r"score >= ([\d.]+)", INIT)[1]
    check("name score", f"score of {score} or more" in page("docs/voice-commands.md"), score)
    print("limits compared: 3")


def page_tables():
    pages = {p.name for p in (ROOT / "docs").glob("*.md")} - {"index.md"}
    for name, prefix in (("docs/index.md", ""), ("README.md", "docs/")):
        rows = table(name, ["Page", "What you get there"])
        linked = {target[len(prefix):] for row in rows
                  for target in re.findall(r"\]\(([^)]+)\)", row[0]) if target.startswith(prefix)
                  and target.endswith(".md")}
        check(f"page table of {name}", linked == pages, f"table {sorted(linked)}, docs/ {sorted(pages)}")
    print(f"pages compared: {len(pages)}")


def examples():
    pages = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
    blocks = 0
    for path in pages:
        for lang, body in re.findall(r"^ *```(json|python)\n(.*?)^ *```", path.read_text(encoding="utf-8"),
                                     re.S | re.M):
            body = "\n".join(line[len(re.match(r" *", body)[0]):] for line in body.splitlines())
            try:
                json.loads(body) if lang == "json" else ast.parse(body)
            except (ValueError, SyntaxError) as error:
                errors.append(f"{path.name}: {lang} block does not parse: {error}")
            blocks += 1
    print(f"json and python blocks parsed: {blocks} (parsed, not run)")


for step in (config_keys, memory_keys, entry_points, bus_messages, voice_commands, languages,
             handler_groups, limits, page_tables, examples):
    step()
for error in errors:
    print("DIFFERENCE", error)
print(f"differences: {len(errors)}")
sys.exit(1 if errors else 0)
