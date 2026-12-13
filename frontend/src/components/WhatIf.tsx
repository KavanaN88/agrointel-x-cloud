import WhatIfStudio from "./whatif/WhatIfStudio";

/** Kept as a thin wrapper so FarmDetail and Dashboard keep working. The full farmer-friendly module lives in components/whatif. */
export default function WhatIf({ farmId }: { farmId: string }) {
  return <WhatIfStudio farmId={farmId} />;
}
