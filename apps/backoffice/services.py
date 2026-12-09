from django.contrib.contenttypes.models import ContentType

from .models import AdminLog


def record_admin_action(actor, target, content):
    """寫入一筆後台操作紀錄：操作者、時間、對象、內容（FR-030）。

    target 是被操作的物件（使用者、刊登、訂單、爭議），不是文字。
    類型、編號與顯示文字由這裡填入，呼叫端不用自己組字串。
    顯示文字只有「類型 #編號」，不複製對象的 Email 或暱稱，帳號刪除後不會殘留個資。
    """
    return AdminLog.objects.create(
        actor=actor,
        actor_label=actor.email,
        target_type=ContentType.objects.get_for_model(target),
        target_id=target.pk,
        target_label=f"{target._meta.verbose_name} #{target.pk}",
        content=content,
    )
