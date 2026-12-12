"use client";
import { Activity } from "lucide-react";
import { ButtonHTMLAttributes, ReactNode } from "react";

export const money = (n: string | number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(
    Number(n),
  );
export function Button({
  children,
  primary,
  danger,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  primary?: boolean;
  danger?: boolean;
}) {
  return (
    <button
      type="button"
      {...props}
      className={`button ${primary ? "primary" : ""} ${danger ? "danger" : ""}`}
    >
      {children}
    </button>
  );
}
export function Field({
  label,
  name,
  type = "text",
  value,
  required = true,
  min,
  max,
  step,
}: {
  label: string;
  name: string;
  type?: string;
  value?: string | number;
  required?: boolean;
  min?: number;
  max?: number;
  step?: string;
}) {
  return (
    <label>
      {label}
      <input
        name={name}
        type={type}
        defaultValue={value}
        required={required}
        min={min}
        max={max}
        step={step}
        autoComplete={
          type === "password"
            ? "current-password"
            : name === "email"
              ? "email"
              : "off"
        }
      />
    </label>
  );
}
export function Brand() {
  return (
    <div className="brand">
      <span>
        <Activity size={22} />
      </span>
      ATLAS <small>TRADING</small>
    </div>
  );
}
export function Card({
  title,
  children,
  action,
}: {
  title?: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className="card">
      {title && (
        <div className="card-head">
          <h2>{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}
