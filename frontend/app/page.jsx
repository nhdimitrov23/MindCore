import BackendStatus from "./backend-status";

export default function Home() {
  return (
    <main
      data-register="loud"
      className="flex min-h-dvh items-center justify-center px-6 py-16 sm:px-12"
    >
      <div className="w-full max-w-3xl">
        <h1 className="text-6xl leading-none font-semibold tracking-tight sm:text-8xl">
          Dead Air
        </h1>
        <BackendStatus />
      </div>
    </main>
  );
}
