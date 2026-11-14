import { BrandBar } from "@/components/TopBar";

export default function AuthLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <>
      <BrandBar />
      <main className="app-body" id="main" tabIndex={-1}>{children}</main>
    </>
  );
}
