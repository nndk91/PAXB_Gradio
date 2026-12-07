from contextlib import asynccontextmanager

from paxb_app import demo

demo.max_file_size = 100 * 1024 * 1024

_original_lifespan = demo.app.router.lifespan_context


@asynccontextmanager
async def lifespan(app):
    async with _original_lifespan(app):
        demo.run_startup_events()
        await demo.run_extra_startup_events()
        yield


demo.app.router.lifespan_context = lifespan

app = demo.app
