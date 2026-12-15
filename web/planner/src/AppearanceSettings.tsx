import {useEffect, useId, useState} from 'react';
type Appearance = 'light' | 'dark' | 'system';
const key = 'campaign-workspace:appearance-v1';
function saved(): Appearance {
  try {const value = localStorage.getItem(key); return value === 'light' || value === 'dark' ? value : 'system';}
  catch {return 'system';}
}
export function AppearanceSettings() {
  const id = useId();
  const [appearance,setAppearance] = useState(saved);
  useEffect(() => {
    const restore = () => setAppearance(saved());
    const show = (event: PageTransitionEvent) => { if (event.persisted) restore(); };
    const sync = (event: StorageEvent) => { if (event.key === key || event.key === null) restore(); };
    window.addEventListener('pageshow', show);
    window.addEventListener('storage', sync);
    return () => {
      window.removeEventListener('pageshow', show);
      window.removeEventListener('storage', sync);
    };
  }, []);
  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme: dark)');
    const apply = () => {document.documentElement.dataset.appearance = appearance === 'system' ? media.matches ? 'dark' : 'light' : appearance;};
    apply(); media.addEventListener('change',apply);
    return () => media.removeEventListener('change',apply);
  },[appearance]);
  return <div className="appearance-setting"><label htmlFor={id}>Appearance</label>
    <select id={id} value={appearance} onChange={event => {
      const next = event.target.value as Appearance; setAppearance(next);
      try {localStorage.setItem(key,next);} catch { /* The active choice still works without persistence. */ }
    }}><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option></select>
  </div>;
}
