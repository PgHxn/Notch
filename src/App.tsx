import { lazy, Suspense } from "react";
import IslandCore from "./components/Island/IslandCore";
import { XENA_ENABLED } from "./components/xena/flag";

// Kondisi konstan: di build Lite chunk Xena dibuang oleh bundler.
const XenaShell = XENA_ENABLED ? lazy(() => import("./components/xena/XenaShell")) : null;

function App() {
  if (XenaShell) {
    return (
      <Suspense fallback={null}>
        <XenaShell />
      </Suspense>
    );
  }
  return <IslandCore />;
}

export default App;
