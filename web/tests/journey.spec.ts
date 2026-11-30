import { test, expect } from "@playwright/test";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";

test("signup, verify, profile, agent, fill, kill and audit", async ({
  page,
}) => {
  const email = `zip-${Date.now()}@example.com`;
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await page.getByRole("button", { name: "Criar conta", exact: true }).click();
  await page.locator('input[name="name"]').fill("ZIP verification");
  await page.locator('input[name="email"]').fill(email);
  await page
    .locator('input[name="password"]')
    .fill("Strong-browser-passphrase-42");
  await page
    .getByRole("button", { name: "Criar conta", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Verificar e-mail" }),
  ).toBeVisible();
  let token = "";
  const directory = path.resolve("../backend/var/mail");
  for (const file of await readdir(directory)) {
    const mail = JSON.parse(await readFile(path.join(directory, file), "utf8"));
    if (mail.to === email && mail.purpose === "verify") token = mail.token;
  }
  expect(token).not.toBe("");
  await page.locator('input[name="token"]').fill(token);
  await page
    .getByRole("button", { name: "Verificar e-mail", exact: true })
    .first()
    .click();
  await page.locator('input[name="email"]').fill(email);
  await page
    .locator('input[name="password"]')
    .fill("Strong-browser-passphrase-42");
  await page
    .getByRole("button", { name: "Entrar", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Seu mercado. Sob controle." }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Perfil do investidor", exact: true })
    .click();
  for (const field of [
    "experience",
    "knowledge",
    "tolerance",
    "loss_capacity",
    "horizon",
  ])
    await page.locator(`select[name="${field}"]`).selectOption("3");
  await page.locator('select[name="liquidity_need"]').selectOption("1");
  await page.getByRole("button", { name: "Salvar", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Elegível para simulação" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Agentes", exact: true })
    .first()
    .click();
  await page.getByRole("button", { name: "Criar agente", exact: true }).click();
  await page.locator('input[name="name"]').fill("Browser trend");
  await page
    .locator("form")
    .getByRole("button", { name: "Criar agente", exact: true })
    .click();
  await expect(page.getByText("Browser trend", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Preparar", exact: true }).click();
  await page.getByRole("button", { name: "Monitorar", exact: true }).click();
  await page
    .getByRole("button", { name: "Simular ordem", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Enviar ordem simulada", exact: true })
    .click();
  await expect(page.getByText("FILLED", { exact: true })).toBeVisible({
    timeout: 15000,
  });
  await page.getByRole("button", { name: "Visão geral", exact: true }).click();
  await expect(
    page.getByText("$99,900.00", { exact: true }).first(),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/dashboard-desktop.png",
    fullPage: true,
  });
  page.once("dialog", (dialog) => dialog.accept());
  await page
    .getByRole("button", { name: "Pausa de emergência", exact: true })
    .click();
  await expect(
    page.getByText("Conta suspensa", { exact: true }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Auditoria", exact: true }).click();
  await expect(
    page.getByText("Cadeia de auditoria íntegra", { exact: true }),
  ).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Visão geral", exact: true }).click();
  await page.screenshot({
    path: "test-results/dashboard-mobile.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});
