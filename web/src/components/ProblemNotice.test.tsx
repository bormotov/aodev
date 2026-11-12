// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import problem from "../../../api/examples/problem.example.json";
import { ProblemNotice } from "./ProblemNotice";

afterEach(cleanup);
it("shows a problem title, detail, and expandable code", () => {
  render(
    <ProblemNotice
      problem={problem as Parameters<typeof ProblemNotice>[0]["problem"]}
    />,
  );
  expect(screen.getByText(problem.title)).toBeTruthy();
  expect(screen.getByText(problem.detail)).toBeTruthy();
  fireEvent.click(screen.getByText("Details"));
  expect(screen.getByText(problem.code)).toBeTruthy();
});
