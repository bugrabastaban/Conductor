# T02 verification

From the repository root, run `make lint` and `make test`. The automated tests
use fictional fixtures, mock HTTP transports, fake DNS results, fixed clocks,
and temporary workspaces. Set up dependencies with `make setup` if needed.

## Manual live search and fetch

Set `TAVILY_API_KEY` in your ignored `.env` using a free-tier key. Set a positive
`TAVILY_RPM` using your account's observed cap or a lower project cap. T00 left
the provider cap unset. For this single-request smoke check, `1` is a valid
operator-selected cap. Use `uv run --locked python` and paste the block below.
It uses a fresh temporary cache so the first search exercises the provider.

```python
exec("""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from conductor.config.providers import make_live_calls
from conductor.config.settings import Settings
from conductor.runtime import RealClock, RealIdGenerator
from conductor.schemas import Specialist
from conductor.tools.builtins import make_tool_executor
from conductor.tools.executor import Invocation
from conductor.tools.schemas import ToolError
from conductor.trace.recorder import InMemoryTraceRecorder


async def verify():
    settings = Settings(tools_mode='live', eval_mode='live')
    settings.cache_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='t02-manual-', dir=settings.cache_dir) as temp:
        settings.cache_dir = Path(temp)
        recorder = InMemoryTraceRecorder()
        executor = make_tool_executor(
            settings, make_live_calls(settings), recorder, RealClock(), RealIdGenerator()
        )
        context = Invocation('t02-manual', 's1', Specialist.RESEARCHER)
        search = await executor.invoke(context, 'web_search', {'query': 'Python documentation list comprehensions'})
        page = await executor.invoke(context, 'fetch_url', {'url': 'https://example.com/'})
        for outcome in (search, page):
            if isinstance(outcome, ToolError):
                raise RuntimeError(outcome.model_dump_json())
        assert search.results and len(search.results) <= 5
        assert page.text and len(page.text) <= 8000
        events = recorder.events_for('t02-manual')
        assert len(events) == 2
        for event in events:
            print(event.name, event.output)


asyncio.run(verify())
""")
```

Expect one to five sensible search results and readable page text from the
public example page. The snippet prints redacted trace previews.

## Tool boundaries

- A sensitive invocation raises `ApprovalRequired` after recording an escalated
  trace. The trusted approval source supplies resolved `sensitive_tool` records
  with `proposed_action` shaped as `{"tool": "send_email", "arguments": {...}}`.
  For `modify`, the resumed call must submit the validated replacement arguments
  stored in `payload`. Only the gated handler writes artifacts under `outbox/`.
- Workspace access supports Windows and Linux on local filesystems. The parent
  of the configured workspace is a trusted application directory. Windows uses
  directory handles that deny deletion while held and verifies reparse status
  before traversal. Linux uses directory-relative no-follow opens and checks
  that pinned directories still match the requested path before reads and
  replacements. Host processes that can remount the workspace or relocate an
  open directory within the final Linux syscall window are outside this
  in-process boundary. Use a workspace writable only by Conductor for hostile
  local environments.
- Fetches pin each hop to a vetted public address and use the original hostname
  for TLS verification. Network timeouts are enforced by async cancellation.
  Local file I/O checks the deadline before publishing a replacement and after
  reads. An operating-system stall in a synchronous syscall can delay the
  timeout response.
