"use client";
export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <div className="notice error" role="alert">
      <h1>Workspace unavailable</h1>
      <p>
        Some source data could not be displayed. No evidence has been changed.
      </p>
      <button className="button" onClick={reset}>
        Try again
      </button>
    </div>
  );
}
