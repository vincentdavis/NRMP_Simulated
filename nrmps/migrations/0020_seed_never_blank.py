# The seed is never blank from parameter schema v2 on. A simulation whose draft had a blank seed (every run drew its
# own) gets the seed of its latest run, so its pipeline still matches its latest results; without runs it gets the
# default seed. The parameters stay schema v1 here; nrmps.params.load_params upgrades them on load.

from django.db import migrations

DEFAULT_SEED = 1234


def fill_seeds(apps, schema_editor):
    Simulation = apps.get_model("nrmps", "Simulation")
    SimulationRun = apps.get_model("nrmps", "SimulationRun")
    for simulation in Simulation.objects.only("pk", "params").iterator():
        params = simulation.params if isinstance(simulation.params, dict) else {}
        run = params.get("run") if isinstance(params.get("run"), dict) else {}
        if run.get("seed", 0) is not None:
            continue
        latest = (
            SimulationRun.objects.filter(simulation_id=simulation.pk).order_by("-number").values_list("seed", flat=True)
        ).first()
        simulation.params = {**params, "run": {**run, "seed": DEFAULT_SEED if latest is None else latest}}
        simulation.save(update_fields=["params"])


class Migration(migrations.Migration):
    dependencies = [
        ("nrmps", "0019_params_schema_v2"),
    ]

    operations = [
        migrations.RunPython(fill_seeds, migrations.RunPython.noop),
    ]
