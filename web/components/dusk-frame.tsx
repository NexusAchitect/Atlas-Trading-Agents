"use client";

import { ReactNode } from "react";

const links = [
  ["/", "Simulação"],
  ["/mercado", "Mercado"],
  ["/laboratorio", "Laboratório"],
  ["/memoria", "Memória"],
  ["/aprovacao", "Aprovação"],
  ["/operacao", "Operação"],
];

export function DuskFrame({
  title,
  lede,
  children,
}: {
  title: string;
  lede: string;
  children: ReactNode;
}) {
  return (
    <div className="dusk">
      <header>
        <div>
          <h1>{title}</h1>
          <p className="quiet">{lede}</p>
        </div>
        <nav className="links">
          {links.map(([href, label]) => (
            <a key={href} href={href}>
              {label}
            </a>
          ))}
        </nav>
      </header>
      <section className="well">{children}</section>
    </div>
  );
}
