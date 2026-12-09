"""期限處理指令（OP-17、FR-019、FR-020、research R-05）。

用法：
    python manage.py process_order_deadlines
    python manage.py process_order_deadlines --now 2026-12-04T12:00:00+08:00

本機用 Windows 工作排程器定時執行；展示與測試時用 --now 指定「現在時間」，不用真的等 3 天。
"""

import datetime

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.orders.services import process_deadlines


def parse_now(value):
    """把 --now 的 ISO 格式字串轉成有時區的時間；沒寫時區時當成專案時區（台北）。"""
    try:
        now = datetime.datetime.fromisoformat(value)
    except ValueError:
        raise CommandError(f"--now 需要 ISO 格式的時間，例如 2026-12-04T12:00:00+08:00；收到的是「{value}」。")
    if timezone.is_naive(now):
        now = timezone.make_aware(now)
    return now


class Command(BaseCommand):
    help = "處理逾期訂單：下單滿 3 天未出貨的自動取消，取貨滿 3 天未確認的自動完成；爭議處理中的訂單不處理。"

    def add_arguments(self, parser):
        parser.add_argument("--now", help="把這個 ISO 格式的時間當成現在（預設為系統時間）。")

    def handle(self, *args, **options):
        now = parse_now(options["now"]) if options["now"] is not None else timezone.now()
        cancelled, completed, failed = process_deadlines(now)
        self.stdout.write(
            f"以 {timezone.localtime(now):%Y-%m-%d %H:%M} 為準："
            f"自動取消 {cancelled} 筆逾期未出貨的訂單，自動完成 {completed} 筆逾期未確認收貨的訂單。"
        )
        if failed:
            # 其他訂單已經處理完；用非零的結束代碼讓排程看得出這次有訂單需要人工檢查
            raise CommandError(f"有 {failed} 筆訂單處理失敗，詳情見 log。")
