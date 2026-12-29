import { act, render, screen } from "@testing-library/react";
import App from "./App";

beforeEach(() => {
    jest.spyOn(global, "fetch").mockResolvedValue({
        json: () => Promise.resolve(["Maple Hill", "Fox Run Meadows"]),
    });
});

afterEach(() => {
    jest.restoreAllMocks();
});

test("renders the header and loads course options", async () => {
    // act() so the mount-time /api/courses fetch settles before asserting.
    await act(async () => {
        render(<App />);
    });

    expect(screen.getByText("HotRound")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Course name")).toBeInTheDocument();
    expect(global.fetch).toHaveBeenCalledWith("/api/courses", { method: "GET" });
});
