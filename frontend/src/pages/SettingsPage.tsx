import { useAuthStore } from '../store/authStore.ts';

const inputClass = "w-full bg-canvas-base border border-canvas-border rounded-lg px-4 py-2.5 text-[14px] text-ink-900 placeholder-ink-400 outline-none font-sans cursor-default";
const labelClass = "block text-[12px] font-medium text-ink-600 mb-1.5";

export function SettingsPage() {
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);

  return (
    <div className="w-full flex flex-col items-center">
      <header className="px-16 pt-20 pb-10 max-w-3xl mx-auto w-full">
        <h1 className="font-editorial text-3xl text-ink-900 font-normal tracking-tight">
          Impostazioni
        </h1>
      </header>

      <div className="px-16 max-w-3xl mx-auto w-full pb-32 flex flex-col gap-12">

        {/* -- Profile Section -- */}
        <section className="bg-canvas-panel border border-canvas-border rounded-2xl p-8">
          <h2 className="text-[10px] font-bold uppercase tracking-[0.2em] text-ink-400 mb-6">
            Profilo
          </h2>

          <div className="grid grid-cols-2 gap-5">
            <div>
              <label htmlFor="settings-name" className={labelClass}>Nome</label>
              <input id="settings-name" type="text" value={user?.name ?? ''} readOnly className={inputClass} />
            </div>
            <div>
              <label htmlFor="settings-surname" className={labelClass}>Cognome</label>
              <input id="settings-surname" type="text" value={user?.surname ?? ''} readOnly className={inputClass} />
            </div>
            <div className="col-span-2">
              <label htmlFor="settings-email" className={labelClass}>Email</label>
              <input id="settings-email" type="email" value={user?.email ?? ''} readOnly className={inputClass} />
            </div>
            <div className="col-span-2">
              <label htmlFor="settings-company" className={labelClass}>Azienda</label>
              <input id="settings-company" type="text" value={user?.company ?? ''} readOnly className={inputClass} />
            </div>
          </div>

          <p className="text-[12px] text-ink-400 mt-4">
            Le informazioni del profilo sono gestite dal tuo provider di identit&agrave;. Contatta l&apos;amministratore per modifiche.
          </p>
        </section>

        {/* -- Account Section -- */}
        <section className="bg-canvas-panel border border-canvas-border rounded-2xl p-8">
          <h2 className="text-[10px] font-bold uppercase tracking-[0.2em] text-ink-400 mb-6">
            Account
          </h2>

          <div className="flex flex-col gap-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-[14px] text-ink-900 font-medium">Ruolo</p>
                <p className="text-[12px] text-ink-400">{user?.role ?? 'user'}</p>
              </div>
            </div>

            {user?.orgId && (
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-[14px] text-ink-900 font-medium">Organizzazione</p>
                  <p className="text-[12px] text-ink-400 font-mono">{user.orgId}</p>
                </div>
              </div>
            )}

            <div className="border-t border-canvas-border pt-4 mt-2">
              <button
                onClick={() => void logout()}
                className="bg-ink-900 text-white px-5 py-2 rounded-full text-[13px] font-medium hover:opacity-80 spring-transition"
              >
                Esci dall&apos;account
              </button>
            </div>
          </div>
        </section>

      </div>
    </div>
  );
}
