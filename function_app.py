"""Azure Functions entry point (Python v2 programming model).

The timer runs the pipeline once a day. The schedule comes from the app setting
CLEARWATT_SCHEDULE (NCRONTAB, UTC), which Terraform sets. If the run raises an error,
the Function execution fails, Application Insights records it and the alert emails you.
"""

import logging

import azure.functions as func

from clearwatt.config import Settings
from clearwatt.pipeline import run_pipeline
from clearwatt.storage import store_from_settings

app = func.FunctionApp()


@app.timer_trigger(schedule="%CLEARWATT_SCHEDULE%", arg_name="timer", run_on_startup=False, use_monitor=True)
def daily_ingest(timer: func.TimerRequest) -> None:
    if timer.past_due:
        logging.warning("ClearWatt timer is running late")
    settings = Settings.from_env()
    summary = run_pipeline(settings, store_from_settings(settings))
    logging.info("ClearWatt run finished: %s", summary)
