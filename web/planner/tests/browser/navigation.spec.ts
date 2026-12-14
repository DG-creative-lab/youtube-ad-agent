import {test, expect} from '@playwright/test';
import {showNavigation} from './navigation';

const headers = {'X-Local-Operator': 'authored-browser-operator'};
test.beforeEach(async ({request, page}) => {
  await request.post('/__test/reset', {headers});
  await page.goto('/#operator=authored-browser-operator');
  await expect(page.getByRole('textbox', {name: 'Campaign request'})).toBeEditable();
});

test('collapsed navigation keeps the workspace above the fold through tablet resizing', async ({page}, info) => {
  const toggle = page.getByRole('button', {name: /^(Show|Hide) navigation$/});
  await page.screenshot({path: `test-results/navigation-${info.project.name}.png`});
  if (info.project.name === 'narrow') {
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(page.getByRole('button', {name: 'Use the offline example'})).toBeInViewport();
  } else {
    await toggle.click();
  }
  for (const width of [700, 591, 590, 760]) {
    await page.setViewportSize({width, height: 850});
    await expect(page.getByRole('textbox', {name: 'Campaign request'})).toBeInViewport();
    expect(await page.getByRole('main').evaluate(el => el.getBoundingClientRect().top)).toBeLessThan(100);
  }
  await toggle.press('Enter');
  const briefs = page.getByRole('link', {name: 'Campaign briefs'});
  await briefs.focus();
  await page.keyboard.press('Escape');
  await expect(toggle).toBeFocused();
  await expect(briefs).toBeHidden();
  await toggle.click();
  await briefs.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(page.getByRole('button', {name: 'Send brief message'})).toBeInViewport();
});

test('saved conversation title remains legible when appearance changes', async ({page}) => {
  await page.getByRole('textbox', {name: 'Campaign request'}).fill('Summarise this campaign.');
  await page.getByRole('button', {name: 'Send request'}).click();
  await expect(page.getByRole('textbox', {name: 'Your message'})).toBeEditable();
  await showNavigation(page);
  const history = page.getByRole('combobox', {name: 'Saved conversations', exact: true});
  await expect(history).toBeVisible();
  const selected = await history.inputValue();
  expect(selected).toBeTruthy();
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({colorScheme});
    await expect(page.locator('html')).toHaveAttribute('data-appearance', colorScheme);
    await expect(history).toHaveValue(selected);
    const contrast = await history.evaluate(el => {
      function luminance(rgb: string) {
        const [r,g,b] = rgb.match(/[0-9]+/g)!.map(value => {
          const c = Number(value) / 255;
          return c <= .04045 ? c/12.92 : ((c+.055)/1.055)**2.4;
        });
        return .2126*r + .7152*g + .0722*b;
      }
      const {color, backgroundColor} = getComputedStyle(el);
      const [a,b] = [luminance(color), luminance(backgroundColor)].sort((a,b) => b-a);
      return (a+.05)/(b+.05);
    });
    expect(contrast).toBeGreaterThanOrEqual(4.5);
  }
});
