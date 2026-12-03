import { useLayoutEffect, useRef, type ReactNode } from 'react';

export default function CenteredAuth({ active, register, children }: { active: boolean; register: boolean; children: ReactNode }) {
  const root = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const element = root.current;
    const form = element?.querySelector<HTMLElement>('.auth-form');
    const brand = element?.querySelector<HTMLElement>('.brand');
    if (!element || !form || !brand) return;
    let frame = 0;
    function measure() {
      if (!element || !form || !brand) return;
      const style = getComputedStyle(element);
      const scale = Number(style.getPropertyValue('--auth-brand-scale')) || .78;
      const gap = parseFloat(style.getPropertyValue('--auth-brand-gap')) || 28;
      // offsetHeight is unaffected by the entrance transform, so measuring during
      // the animation cannot move its target or cause a jump at the end.
      const brandHeight = brand.offsetHeight * scale;
      const height = `${brandHeight}px`;
      const content = `${brandHeight + gap + form.offsetHeight}px`;
      if (element.style.getPropertyValue('--auth-brand-height') !== height) element.style.setProperty('--auth-brand-height', height);
      if (element.style.getPropertyValue('--auth-content-height') !== content) element.style.setProperty('--auth-content-height', content);
    }
    measure();
    const schedule = () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; measure(); }); };
    const observer = new ResizeObserver(schedule);
    observer.observe(form); observer.observe(brand);
    window.addEventListener('resize', schedule);
    return () => { cancelAnimationFrame(frame); observer.disconnect(); window.removeEventListener('resize', schedule); };
  }, [active, register]);
  return <main ref={root} className={`auth-screen centered-auth ${active ? 'auth-open' : ''} ${register ? 'auth-register' : ''}`}>{children}</main>;
}
