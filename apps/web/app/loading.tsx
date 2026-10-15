import { Mark } from "@/components/brand";
export default function Loading() {
  return (
    <div className="brand-loading" role="status">
      <Mark />
      Loading source workspace…
    </div>
  );
}
