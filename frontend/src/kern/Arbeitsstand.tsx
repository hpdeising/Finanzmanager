// SPDX-License-Identifier: AGPL-3.0-or-later
// Zeigt, dass der Server gerade an etwas Längerem arbeitet, mit der vergangenen Zeit. Die Sekunden
// sind nur zu sehen und werden nicht vorgelesen.
import { useEffect, useState } from "react";

export function Arbeitsstand({ text }: { text: string }) {
  const [sekunden, setSekunden] = useState(0);
  useEffect(() => {
    const beginn = Date.now();
    const uhr = setInterval(() => setSekunden(Math.round((Date.now() - beginn) / 1000)), 1000);
    return () => clearInterval(uhr);
  }, []);
  return (
    <div className="fm-stapel-eng">
      <p className="fm-klein" role="status">
        {text}
      </p>
      <progress className="fm-arbeitsstand" aria-label={text} />
      {sekunden > 2 && (
        <p className="fm-klein fm-leise" aria-hidden="true">
          Seit {sekunden} Sekunden
        </p>
      )}
    </div>
  );
}
