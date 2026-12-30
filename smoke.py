"""Run against the standalone demo using Playwright and Edge."""
from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge")
    for width in [320, 390, 430, 560, 768, 900, 1350]:
        p = browser.new_page(viewport={"width":width,"height":844})
        p.set_default_timeout(2500)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(Path("Twine.html").absolute().as_uri())
        p.locator("article").first.wait_for()
        p.evaluate("document.fonts.ready")
        assert p.evaluate("document.documentElement.scrollWidth") == width
        assert p.evaluate("[...document.querySelectorAll('.cats button')].every(b=>b.scrollWidth<=b.clientWidth)")
        def click(text):
            p.get_by_text(text, exact=True).first.click()
        if width in (320,390,1350):
            p.locator(".like").first.click()
            click("Избранное")
            assert p.locator("article").count()==1
            click("Каталог")
            click("Игры")
            assert p.locator("article").count()==1
            click("Все товары")
            p.locator(".search input").fill("steam")
            assert p.locator("article").count()==1
            p.locator(".search button").click()
            p.locator(".balance").click()
            p.locator("dialog input").fill("49")
            assert p.locator("dialog .primary").is_disabled()
            click("50")
            p.locator("dialog .primary").click()
            p.locator("article .product").first.click()
            p.locator("dialog input").fill("@test")
            p.locator("dialog .primary").click()
            assert p.locator("dialog input").input_value()=="900"
            p.locator("dialog .primary").click()
            assert p.locator("dialog input").input_value()=="@test"
            p.locator("dialog .primary").click()
            click("Мои покупки")
            assert p.locator(".record").count()==1
            p.locator(".actions .icon").click()
            click("Дневная")
            if width<870: click("Профиль")
            else: p.locator(".actions .avatar").click()
            click("Промокод")
            p.locator("dialog input").fill("twinee")
            click("Активировать")
            click("Админ-панель")
            click("Добавить товар")
            fields=p.locator("dialog input")
            fields.nth(0).fill("Demo")
            fields.nth(1).fill("One")
            click("Сохранить")
            p.reload()
            assert p.locator("article").count()==11
            assert p.locator(".app").get_attribute("data-theme")=="light"
            assert p.locator(".balance").inner_text()=="50"
            click("Покупки")
            assert p.locator(".record").count()==1
        assert not errors, errors
        print(width,"OK")
        p.close()
    browser.close()
