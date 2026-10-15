import Link from "next/link";
export default function NotFound() {
  return (
    <div className="notice">
      <h1>Source not found</h1>
      <Link href="/samples">Return to the validated sample library</Link>
    </div>
  );
}
