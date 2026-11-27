import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { expect, test } from "vitest";
import App from "./App";

test("shows the complete optimizer workflow", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: /smart manufacturing optimizer/i })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /load demo factory/i })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /generate or-tools baseline/i })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /run ppo-guided hybrid/i })).toBeInTheDocument();
  expect(screen.getByText(/reinforcement learning/i)).toBeInTheDocument();
});
