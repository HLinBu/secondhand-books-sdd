from django.contrib.auth.tokens import PasswordResetTokenGenerator


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    """Email 驗證連結用的 token（OP-02、FR-002）。

    沿用 Django 重設密碼 token 的做法：token 由 SECRET_KEY 簽出，不需要另開資料表，
    有效期限是 settings.PASSWORD_RESET_TIMEOUT（Django 預設 3 天）。

    雜湊值納入 email_verified 與 email：
    - 驗證完成後 email_verified 改變，同一個連結就不能再用
    - Email 之後如果改了，舊信箱收到的連結也跟著失效
    不納入密碼與 last_login，所以未驗證的使用者先登入再點連結仍然有效。
    """

    # 和重設密碼的 token 用不同的 salt，兩種 token 不能互相冒用
    key_salt = "apps.accounts.tokens.EmailVerificationTokenGenerator"

    def _make_hash_value(self, user, timestamp):
        return f"{user.pk}{timestamp}{user.email_verified}{user.email}"


email_verification_token = EmailVerificationTokenGenerator()
