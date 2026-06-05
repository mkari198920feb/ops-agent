"""
CLI for ops-agent.

Nothing fancy — click for argument parsing, rich for output.
The three main commands:
  - chat: interactive session
  - ask:  one-shot query
  - index: manage the runbook index
  - logs:  analyze a log file or stdin
"""

from __future__ import annotations

import sys
from pathlib import Path

import click
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.theme import Theme

from ops_agent import __version__

console = Console(theme=Theme({"info": "dim cyan", "warn": "yellow", "error": "bold red"}))


def _print_response(text: str) -> None:
    """Render agent response as markdown in the terminal."""
    console.print(Markdown(text))


@click.group()
@click.version_option(version=__version__, prog_name="ops-agent")
def cli() -> None:
    """ops-agent — Claude-powered SRE assistant."""
    pass


# ------------------------------------------------------------------
# chat
# ------------------------------------------------------------------

@cli.command()
@click.option("--model", default=None, help="Override the model (e.g. claude-opus-4-20250514)")
def chat(model: str | None) -> None:
    """Start an interactive chat session."""
    from ops_agent.agent.core import OpsAgent
    from ops_agent.config import settings

    if model:
        settings.anthropic_model = model

    try:
        settings.validate_key()
    except RuntimeError as e:
        console.print(f"[error]{e}[/error]")
        sys.exit(1)

    agent = OpsAgent()

    console.print(Panel(
        f"[bold]ops-agent[/bold] v{__version__}  |  model: [cyan]{settings.anthropic_model}[/cyan]\n"
        "[dim]Type your question. 'exit' or Ctrl-C to quit. 'reset' to clear history.[/dim]",
        border_style="dim",
    ))

    while True:
        try:
            user_input = Prompt.ask("\n[bold green]you[/bold green]")
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]bye[/dim]")
            break

        if user_input.strip().lower() in ("exit", "quit", "q"):
            console.print("[dim]bye[/dim]")
            break

        if user_input.strip().lower() == "reset":
            agent.reset()
            console.print("[info]conversation cleared[/info]")
            continue

        if not user_input.strip():
            continue

        with console.status("[dim]thinking...[/dim]", spinner="dots"):
            try:
                response = agent.chat(user_input)
            except Exception as e:
                console.print(f"[error]Error: {e}[/error]")
                continue

        console.print("\n[bold blue]agent[/bold blue]")
        _print_response(response)


# ------------------------------------------------------------------
# ask (one-shot)
# ------------------------------------------------------------------

@cli.command()
@click.argument("question", nargs=-1, required=True)
@click.option("--model", default=None, help="Override the model")
@click.option("--raw", is_flag=True, default=False, help="Print raw text without markdown rendering")
def ask(question: tuple[str, ...], model: str | None, raw: bool) -> None:
    """Ask a single question and print the response."""
    from ops_agent.agent.core import OpsAgent
    from ops_agent.config import settings

    if model:
        settings.anthropic_model = model

    try:
        settings.validate_key()
    except RuntimeError as e:
        console.print(f"[error]{e}[/error]")
        sys.exit(1)

    q = " ".join(question)
    agent = OpsAgent()

    with console.status("[dim]...[/dim]", spinner="dots"):
        response = agent.chat(q)

    if raw:
        print(response)
    else:
        _print_response(response)


# ------------------------------------------------------------------
# index
# ------------------------------------------------------------------

@cli.command()
@click.argument("directory", type=click.Path(exists=True, file_okay=False, path_type=Path), required=False)
@click.option("--reset", is_flag=True, default=False, help="Clear existing index before re-indexing")
@click.option("--list", "list_sources", is_flag=True, default=False, help="List indexed files")
def index(directory: Path | None, reset: bool, list_sources: bool) -> None:
    """Index a directory of runbooks/docs for RAG."""
    from ops_agent.rag import VectorStore, chunk_directory

    store = VectorStore()

    if list_sources:
        sources = store.list_sources()
        if not sources:
            console.print("[info]No documents indexed yet.[/info]")
        else:
            console.print(f"[info]{store.count()} chunks from {len(sources)} file(s):[/info]")
            for s in sources:
                console.print(f"  {s}")
        return

    if directory is None:
        console.print("[error]Provide a directory to index, or use --list.[/error]")
        sys.exit(1)

    if reset:
        store.reset()
        console.print("[warn]Index cleared.[/warn]")

    console.print(f"[info]Chunking {directory}...[/info]")
    chunks = chunk_directory(directory)

    if not chunks:
        console.print("[warn]No supported files found (.md, .txt, .rst).[/warn]")
        return

    console.print(f"[info]Embedding {len(chunks)} chunks (this may take a minute on first run)...[/info]")
    with console.status("[dim]embedding...[/dim]", spinner="dots"):
        written = store.add_chunks(chunks)

    console.print(f"[bold green]Done.[/bold green] {written} chunks indexed. Total in store: {store.count()}")


# ------------------------------------------------------------------
# logs
# ------------------------------------------------------------------

@cli.command()
@click.argument("logfile", type=click.Path(path_type=Path), required=False)
@click.option("--question", "-q", default=None, help="Specific question about the logs")
@click.option("--model", default=None, help="Override the model")
def logs(logfile: Path | None, question: str | None, model: str | None) -> None:
    """
    Analyze a log file.

    Pass a file path, or use '-' to read from stdin:

        tail -n 500 /var/log/app.log | ops-agent logs -
    """
    import sys as _sys

    import anthropic as _anthropic

    from ops_agent.config import settings
    from ops_agent.tools.log_parser import parse_stream, summarize

    if model:
        settings.anthropic_model = model

    try:
        settings.validate_key()
    except RuntimeError as e:
        console.print(f"[error]{e}[/error]")
        _sys.exit(1)

    # read input
    if logfile is None or str(logfile) == "-":
        if sys.stdin.isatty():
            console.print("[error]Pipe logs in or provide a file path.[/error]")
            _sys.exit(1)
        console.print("[info]Reading from stdin...[/info]")
        lines = parse_stream(sys.stdin)
    else:
        if not logfile.exists():
            console.print(f"[error]File not found: {logfile}[/error]")
            _sys.exit(1)
        with logfile.open() as f:
            lines = parse_stream(f)

    if not lines:
        console.print("[warn]No log lines parsed.[/warn]")
        return

    summary = summarize(lines)

    # build context for Claude
    error_snippet = "\n".join(f"- {e}" for e in summary.error_lines[:15])
    top_msgs = "\n".join(f"  ({count}x) {msg}" for msg, count in summary.top_messages[:10])

    context = f"""Log file summary:
- Total lines: {summary.total_lines}
- Format: {summary.parse_format}
- Level counts: {summary.level_counts}
- Has stack traces: {summary.has_stacktraces}

Most frequent error/warn messages:
{error_snippet or '(none)'}

Most common message patterns (count, prefix):
{top_msgs}
"""

    user_q = question or "What's going wrong in these logs? Give me the key issues and likely causes."
    prompt = f"{context}\n\nQuestion: {user_q}"

    client = _anthropic.Anthropic(api_key=settings.anthropic_api_key)
    with console.status("[dim]analyzing...[/dim]", spinner="dots"):
        resp = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=1500,
            system=(
                "You are an SRE analyzing logs. Be specific about errors, their likely causes, "
                "and concrete next steps. Don't pad the response."
            ),
            messages=[{"role": "user", "content": prompt}],
        )

    _print_response(resp.content[0].text)
