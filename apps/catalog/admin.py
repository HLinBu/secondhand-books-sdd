"""這個 app 的後台畫面註冊在 backoffice 的 admin.py。

後台畫面要用 backoffice 的 LoggedModelAdmin 與 operations，而這個 app 不能依賴 backoffice
（HW5 design review #4），所以畫面放在 backoffice，這裡不註冊任何 model。
"""
