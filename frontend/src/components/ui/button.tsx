import type { ButtonHTMLAttributes, ReactNode } from "react";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md"; icon?: ReactNode };
export function Button({ variant = "secondary", size = "md", icon, className = "", children, ...props }: Props) {
  return <button className={`button button-${variant} button-${size} ${className}`} {...props}>{icon}{children}</button>;
}
