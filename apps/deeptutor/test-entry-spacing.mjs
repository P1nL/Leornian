import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { upstream } from "./prepare.mjs";

const require = createRequire(join(upstream, "web/package.json"));
const { chromium } = require("playwright");
const { bundle } = require("lightningcss");
const filename = fileURLToPath(new URL("./web/leornian/entry-spacing.css", import.meta.url));
const css = bundle({ filename, minify: true }).code.toString();
const sidebar = bundle({
  filename: fileURLToPath(new URL("./web/leornian/ProductSidebar.module.css", import.meta.url)),
  cssModules: true, minify: true,
});
const edge = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const browser = await chromium.launch({
  executablePath: process.env.LEORNIAN_TEST_BROWSER ||
    [chromium.executablePath(), edge].find(path => existsSync(path)),
});

try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  await page.setContent(`
    <html data-ui-layout="modern"><head><style>
      :root { --accent: #383532; --border: #999; --popover: #242322; --primary: #d4734b; --muted-foreground: #9b9590; --ring: var(--primary); }
      :focus-visible { outline: 2px solid var(--ring); }
      input.border { border: 1px solid var(--border); }
      .dt-fav-search:focus-within { box-shadow: 0 0 0 4px var(--primary); }
      [aria-pressed="true"] { border: 2px solid var(--primary); }
      button:not(.baseline-node), .w-full { display: block; height: 32px; width: 200px; }
      .bank-nodes { list-style: none; margin: 0; padding: 0; }
      .baseline-node { background: transparent; border: 0; line-height: 22px; }
      .grid { display: grid; gap: 4px; }
      [aria-orientation="horizontal"], .dt-cal-color-grid { display: flex; }
    </style></head><body>
      <select><option>新建学习目标</option><option hidden>隐藏</option>
        <option>学习会话</option><optgroup label="历史"><option>第一条</option><option>第二条</option></optgroup>
      </select>
      <div role="menu"><div id="nested"><button role="menuitem">甲</button><button role="menuitem">乙</button></div></div>
      <div role="listbox" class="dt-choice-list" id="wrapped"><span><button role="option">甲</button></span><button role="option">乙</button></div>
      <div data-popup-motion><div class="overflow-y-auto py-1" id="model"><div class="w-full">甲</div><a class="w-full">乙</a></div></div>
      <div role="menu" class="dt-divided-options" id="divided"><button>甲</button><button>乙</button></div>
      <div role="menu" class="grid" id="existing"><button>甲</button><button>乙</button></div>
      <div role="menu" aria-orientation="horizontal" id="horizontal"><button>甲</button><button>乙</button></div>
      <div role="menu"><div class="dt-cal-color-grid" id="palette"><button role="menuitemradio">甲</button><button role="menuitemradio">乙</button></div></div>
      <input class="border" aria-label="设置项">
      <label class="dt-fav-search"><input aria-label="搜索收藏"></label>
      <button aria-pressed="true">已选模型</button>
      <aside class="dt-product-sidebar ${sidebar.exports.sidebar.name}" style="--sidebar-width: 188px">
        <section class="${sidebar.exports.bankTree.name}"><section>
          <button class="dt-navigation-row" aria-expanded="true">温度转换</button>
          <div><ol class="bank-nodes">
            <li><button class="baseline-node" aria-current="page"><span>1. 编写摄氏与华氏转换函数</span></button></li>
            <li><button class="baseline-node"><span>2. 用已知数值验证转换结果</span></button></li>
            <li><button class="baseline-node"><span>3. 格式化转换结果</span></button></li>
          </ol></div>
        </section></section>
      </aside>
    </body></html>`);
  await page.addStyleTag({ content: css });
  await page.addStyleTag({ content: sidebar.code.toString() });
  const select = page.locator("select");
  const focusAppearance = () => select.evaluate(element => {
    const style = getComputedStyle(element);
    return [style.outlineColor, style.outlineWidth, getComputedStyle(element.selectedOptions[0], "::checkmark").color];
  });
  await select.click();
  assert.equal(await select.evaluate(element => element.matches(":open")), true);
  assert.equal(await select.evaluate(element => getComputedStyle(element).outlineStyle), "none");
  await page.keyboard.press("Escape");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Shift+Tab");
  assert.deepEqual(await focusAppearance(), ["rgb(155, 149, 144)", "2px", "rgb(212, 115, 75)"]);
  await page.addStyleTag({ content: ":root { --primary: #b0501e; --muted-foreground: #6d645a; }" });
  assert.deepEqual(await focusAppearance(), ["rgb(109, 100, 90)", "2px", "rgb(176, 80, 30)"]);
  await select.press("Space");
  const positions = () => select.evaluate(element => Array.from(element.options)
    .filter(option => !option.hidden).map(option => option.getBoundingClientRect().toJSON()));
  const rows = await positions();
  assert.ok(rows[0].height > 0, "the browser must expose the open base-select picker");
  assert.equal(rows[1].top - rows[0].bottom, 4);
  assert.ok(rows[2].top - rows[1].bottom >= 4);
  assert.equal(rows[3].top - rows[2].bottom, 4);
  await page.mouse.move(rows[1].left + 12, rows[1].top + 12);
  const highlights = await select.evaluate(element => [":focus", ":hover"].map(state => {
    const option = element.querySelector(`option${state}`);
    return [option?.index, option && getComputedStyle(option).backgroundColor];
  }));
  assert.deepEqual(highlights, [[0, "rgb(56, 53, 50)"], [2, "rgb(56, 53, 50)"]]);
  assert.deepEqual(await positions(), rows, "hover must not move any option");
  await page.keyboard.press("ArrowDown");
  assert.equal(await select.locator("option:focus").textContent({ timeout: 1500 }), "学习会话");
  await page.keyboard.press("Escape");
  assert.equal(await select.inputValue(), "新建学习目标");

  for (const [id, expected] of Object.entries({ nested: 4, wrapped: 4, model: 4, divided: 9, existing: 4, horizontal: 0, palette: 0 })) {
    const distance = await page.locator(`#${id}`).evaluate(list => {
      const [first, second] = Array.from(list.children, item => item.getBoundingClientRect());
      return second.left >= first.right ? second.top - first.top : second.top - first.bottom;
    });
    assert.equal(distance, expected, `${id}: unexpected spacing`);
  }
  const separator = await page.locator("#divided button + button").evaluate(item => {
    const line = getComputedStyle(item, "::before");
    return [line.top, line.height];
  });
  assert.deepEqual(separator, ["-5px", "1px"], "the separator must leave 4px clear on both sides");
  const field = page.getByLabel("设置项");
  const idle = await field.evaluate(element => getComputedStyle(element).borderColor);
  await field.click();
  assert.notEqual(await field.evaluate(element => getComputedStyle(element).borderColor), idle);
  assert.equal(await field.evaluate(element => getComputedStyle(element).outlineStyle), "none");
  const search = page.getByLabel("搜索收藏");
  await search.click();
  assert.equal(await search.evaluate(element => getComputedStyle(element).outlineStyle), "none");
  assert.match(await page.locator(".dt-fav-search").evaluate(element => getComputedStyle(element).boxShadow), /inset/);
  const card = page.getByRole("button", { name: "已选模型" });
  await card.click();
  assert.deepEqual(await card.evaluate(element => [getComputedStyle(element).outlineStyle, getComputedStyle(element).borderColor]), ["none", "rgb(176, 80, 30)"]);
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  assert.deepEqual(await card.evaluate(element => [getComputedStyle(element).outlineColor, getComputedStyle(element).borderColor]), ["rgb(109, 100, 90)", "rgb(176, 80, 30)"]);
  const nodes = page.locator(".bank-nodes .baseline-node");
  await nodes.nth(1).hover();
  const bank = await nodes.evaluateAll(buttons => buttons.map(button => {
    const { top, bottom, height } = button.getBoundingClientRect();
    return { top, bottom, height, background: getComputedStyle(button).backgroundColor };
  }));
  assert.ok(bank[0].height > bank[2].height, "the first node title should wrap");
  assert.equal(bank[0].background, bank[1].background);
  assert.notEqual(bank[1].background, bank[2].background);
  assert.deepEqual(bank.slice(1).map((row, index) => row.top - bank[index].bottom), [3, 3]);
  console.log("Entry spacing and focus passed: picker, seven layouts, search, form, selection and question bank.");
} finally {
  await browser.close();
}
