import logging

import azure.functions as func

from energyStorageResources import export_previous_day_csv


app = func.FunctionApp()


@app.function_name(name="energy_storage_resources_previous_day")
@app.schedule(
    schedule="0 6 0 * * *",
    arg_name="timer",
    run_on_startup=False,
    use_monitor=True,
)
def energy_storage_resources_previous_day(timer: func.TimerRequest) -> None:
    if timer.past_due:
        logging.warning("La ejecucion programada de Energy Storage Resources Previous Day va con retraso.")

    output_path = export_previous_day_csv()
    logging.info("CSV exportado: %s", output_path)
