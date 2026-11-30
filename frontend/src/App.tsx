import { useState } from "react";
import { ErrorBoundary } from "./components/layout/ErrorBoundary";
import { SplitScreenJudgeShell } from "./components/layout/SplitScreenJudgeShell";
import { CareSessionProvider } from "./hooks/useCareSession";

export function App() {
  const [sessionEpoch, setSessionEpoch] = useState(0);

  return (
    <ErrorBoundary onResetSession={() => setSessionEpoch((prev) => prev + 1)}>
      <CareSessionProvider key={sessionEpoch}>
        <SplitScreenJudgeShell />
      </CareSessionProvider>
    </ErrorBoundary>
  );
}

export default App;
