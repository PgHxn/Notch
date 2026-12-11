import { lazy, Suspense } from "react";
import IslandCore from "./components/Island/IslandCore";
import { XENO_ENABLED } from "./components/xeno/flag";

// Dead-code di build Lite: kondisi konstan membuat chunk Xeno tidak ikut bundle.
const XenoRoot = XENO_ENABLED ? lazy(() => import("./components/xeno/XenoRoot")) : null;

function App() {
  return (
    <>
      <IslandCore />
      {XenoRoot && (
        <Suspense fallback={null}>
          <XenoRoot />
        </Suspense>
      )}
    </>
  );
}

export default App;
