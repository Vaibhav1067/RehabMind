import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const tab = (page: Page, name: "Patient" | "Clinician") =>
  page
    .getByRole("navigation", { name: "Choose a side of the app" })
    .getByRole("link", { name });

async function expectFitsAndIsAccessible(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  expect(violations).toEqual([]);
}

test("the site opens straight into the app, with no sign-in", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/patient$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Hello, Alex",
  );
  await expect(page.getByRole("button", { name: "Sign out" })).toHaveCount(0);

  await page.goto("/login"); // old links and bookmarks still work
  await expect(page).toHaveURL(/\/patient$/);
});

test("a link to the clinician side opens the clinician side", async ({
  page,
}) => {
  await page.goto("/clinician");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Your patients",
  );
});

test("an answer given as the patient shows on the clinician side", async ({
  page,
}) => {
  await page.goto("/");
  await tab(page, "Clinician").click();
  await page.getByRole("link", { name: "Alex" }).click();
  await page.getByRole("link", { name: "Sessions" }).click();
  await expect(page.getByText("In progress")).toHaveCount(0);

  await tab(page, "Patient").click();
  await page.getByRole("link", { name: "Start practice" }).click();
  await page.getByRole("button", { name: /not sure/i }).click();
  await tab(page, "Clinician").click();
  await page.getByRole("link", { name: "Alex" }).click();
  await page.getByRole("link", { name: "Sessions" }).click();
  await expect(page.getByText("In progress").first()).toBeVisible();
});

for (const [name, viewport] of [
  ["phone", { width: 375, height: 812 }],
  ["laptop", { width: 1366, height: 768 }],
] as const) {
  test(`both sides fit and are accessible on a ${name}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto("/");
    await expect(tab(page, "Patient")).toHaveAttribute("aria-current", "true");
    await expectFitsAndIsAccessible(page);
    await tab(page, "Clinician").click();
    await expect(tab(page, "Clinician")).toHaveAttribute(
      "aria-current",
      "true",
    );
    await expect(page.getByRole("link", { name: "Alex" })).toBeVisible();
    await expectFitsAndIsAccessible(page);
  });
}
