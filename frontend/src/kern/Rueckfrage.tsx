// SPDX-License-Identifier: AGPL-3.0-or-later
// Ein Knopf für etwas, das sich nicht zurücknehmen lässt: Der erste Klick fragt nach, erst der
// zweite führt es aus.
import { useState } from "react";

import { Knopf } from "./formular";

export function Rueckfrage({
  text,
  frage,
  ja,
  tue,
}: {
  text: string;
  /** Was danach gilt, in einem Satz. */
  frage: string;
  ja: string;
  tue: () => Promise<void>;
}) {
  const [offen, setOffen] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  if (!offen) return <Knopf onClick={() => setOffen(true)}>{text}</Knopf>;
  return (
    <div className="fm-stapel-eng" role="group" aria-label={text}>
      <p className="kern-body">{frage}</p>
      <div className="fm-aktionen">
        <Knopf
          art="secondary"
          gesperrt={laeuft}
          onClick={() => {
            setLaeuft(true);
            void tue().finally(() => {
              setLaeuft(false);
              setOffen(false);
            });
          }}
        >
          {ja}
        </Knopf>
        <Knopf onClick={() => setOffen(false)}>Nein, zurück</Knopf>
      </div>
    </div>
  );
}
