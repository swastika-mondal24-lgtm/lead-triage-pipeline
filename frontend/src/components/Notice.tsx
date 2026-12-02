// Small shared states, so no screen is ever blank: loading, empty, or an error with a retry.
export function Loading({ text = "Loading..." }: { text?: string }) {
  return <p className="py-6 text-center text-sm text-gray-500">{text}</p>;
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
      {message}
      {onRetry && (
        <button onClick={onRetry} className="ml-3 underline">
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ text }: { text: string }) {
  return <p className="py-6 text-center text-sm text-gray-500">{text}</p>;
}