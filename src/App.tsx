import { lazy, Suspense } from "react";
import IslandCore from "./components/Island/IslandCore";
import { XENA_ENABLED } from "./components/xena/flag";

// Kondisi konstan: di build Lite chunk Xena dibuang oleh bundler.
const XenaEntry = XENA_ENABLED ? lazy(() => import("./components/xena/XenaEntry")) : null;

function App() {
  if (XenaEntry) {
    return (
      <Suspense fallback={null}>
        <XenaEntry />
      </Suspense>
    );
  }
  return <IslandCore />;
}

export default App;
