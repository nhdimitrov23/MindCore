import BackendStatus from "./backend-status";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-2xl items-center px-6 py-16 sm:px-10">
      <div className="w-full rounded-2xl border border-stone-300 bg-white p-8 sm:p-12">
        <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">LiberHack</h1>
        <div className="mt-8 border-t border-stone-200 pt-5">
          <BackendStatus />
        </div>
      </div>
    </main>
  );
}
