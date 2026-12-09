import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def fill_actor_label(apps, schema_editor):
    """既有紀錄補上操作者 Email 的快照。"""
    AdminLog = apps.get_model("backoffice", "AdminLog")
    for log in AdminLog.objects.select_related("actor").iterator():
        log.actor_label = log.actor.email
        log.save(update_fields=["actor_label"])


class Migration(migrations.Migration):
    """HW5 design review #2：操作者可為空並保留快照；對象改成類型、編號、顯示文字。"""

    dependencies = [
        ("backoffice", "0001_initial"),
        ("contenttypes", "0002_remove_content_type_name"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameField(model_name="adminlog", old_name="target", new_name="target_label"),
        migrations.AddField(
            model_name="adminlog",
            name="actor_label",
            field=models.CharField(default="", max_length=254, verbose_name="操作者（當時的 Email）"),
            preserve_default=False,
        ),
        migrations.RunPython(fill_actor_label, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="adminlog",
            name="actor",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="admin_logs",
                to=settings.AUTH_USER_MODEL,
                verbose_name="操作者",
            ),
        ),
        migrations.AddField(
            model_name="adminlog",
            name="target_type",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="contenttypes.contenttype",
                verbose_name="對象類型",
            ),
        ),
        migrations.AddField(
            model_name="adminlog",
            name="target_id",
            field=models.PositiveBigIntegerField(null=True, verbose_name="對象編號"),
        ),
        migrations.AddIndex(
            model_name="adminlog",
            index=models.Index(fields=["target_type", "target_id"], name="adminlog_target_idx"),
        ),
    ]
