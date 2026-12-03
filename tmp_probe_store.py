import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.goto("https://loja.infinitepay.io/docecozinhaliviacorrea", wait_until="load", timeout=60000)
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception as e:
            print("networkidle timeout", e)
        await page.wait_for_timeout(1500)
        # Try to find "Todos" category element
        todos = await page.locator("text=Todos").all()
        print("Todos elements:", len(todos))
        for i,t in enumerate(todos[:10]):
            try:
                print(i, await t.inner_text(), await t.evaluate("el => el.tagName + '|' + (el.className||'')"))
            except Exception as e:
                print(i, e)
        # collect product links
        links = await page.eval_on_selector_all('a[href*="/docecozinhaliviacorrea/"]', "els => els.map(e => e.href)")
        # also any product-like links
        all_links = await page.eval_on_selector_all('a[href]', "els => [...new Set(els.map(e=>e.href))]")
        prod_links = [l for l in all_links if '/docecozinhaliviacorrea/' in l and l.rstrip('/').split('/')[-1] != 'docecozinhaliviacorrea']
        print("prod_links", len(prod_links))
        for l in prod_links[:30]:
            print(l)
        await browser.close()

asyncio.run(main())
