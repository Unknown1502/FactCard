import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import SetupForm, { validateSetup } from "@/components/SetupForm";
import { ApiRequestError, api } from "@/lib/api";

const ok = { product_name: "Quickly", product_description: "Quickly sets up in ten minutes.", target_customer: "Small firms", positioning_hypothesis: "We are easier to deploy" };

beforeEach(() => { vi.spyOn(api, "runtime").mockResolvedValue({ snapshots: [] } as never); });

test("validateSetup requires fields and at least one URL", () => {
  const e = validateSetup({ product_name: "", product_description: "x", target_customer: "", positioning_hypothesis: "" }, [{ name: "", urls: [{ url: "", source_type: "PRICING" }] }], "LIVE", "");
  expect(Object.keys(e).sort()).toEqual(["positioning_hypothesis", "product_description", "product_name", "target_customer", "urls"]);
  expect(validateSetup(ok, [{ name: "", urls: [{ url: "ftp://x.com", source_type: "PRICING" }] }], "LIVE", "").urls).toMatch(/http/);
  expect(validateSetup(ok, [{ name: "", urls: [{ url: "https://acme.com/pricing", source_type: "PRICING" }] }], "LIVE", "")).toEqual({});
});

test("submitting an empty form shows field errors and does not call the API", async () => {
  const create = vi.spyOn(api, "createRun");
  render(<SetupForm onCreated={() => undefined} />);
  await userEvent.click(screen.getByRole("button", { name: "Start research" }));
  expect(await screen.findByText("Enter your product name.")).toBeInTheDocument();
  expect(screen.getByText("Add at least one competitor page URL.")).toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
});

test("shows server-side URL safety errors next to the URL field", async () => {
  vi.spyOn(api, "checkUrl").mockRejectedValue(new ApiRequestError(422, "UNSAFE_URL", "URL resolves to a non-public network address."));
  render(<SetupForm onCreated={() => undefined} />);
  const url = screen.getByLabelText("Public page URL");
  await userEvent.type(url, "http://169.254.169.254/");
  await userEvent.tab();
  expect(await screen.findByText("URL resolves to a non-public network address.")).toBeInTheDocument();
  expect(url).toHaveAttribute("aria-invalid", "true");
});

test("creates the research, starts it and reports the new id", async () => {
  const create = vi.spyOn(api, "createRun").mockResolvedValue({ research_run_id: "r9" });
  const exec = vi.spyOn(api, "execute").mockResolvedValue({ status: "COLLECTING" });
  vi.spyOn(api, "checkUrl").mockResolvedValue({ ok: true });
  const done = vi.fn();
  render(<SetupForm onCreated={done} />);
  await userEvent.type(screen.getByLabelText("Product name"), ok.product_name);
  await userEvent.type(screen.getByLabelText("What it does"), ok.product_description);
  await userEvent.type(screen.getByLabelText("Ideal customer"), ok.target_customer);
  await userEvent.type(screen.getByLabelText("Positioning hypothesis to test"), ok.positioning_hypothesis);
  await userEvent.type(screen.getByLabelText("Public page URL"), "https://acme.test/pricing");
  await userEvent.type(screen.getByLabelText(/Manual baseline/), "90");
  await userEvent.click(screen.getByRole("button", { name: "Start research" }));
  await waitFor(() => expect(done).toHaveBeenCalledWith("r9"));
  const body = create.mock.calls[0][0] as Record<string, unknown>;
  expect(body.manual_baseline_seconds).toBe(5400);
  expect(body.baseline_kind).toBe("ESTIMATED");
  expect(exec).toHaveBeenCalledWith("r9");
});
