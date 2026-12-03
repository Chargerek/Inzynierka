"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { useAuth } from "@/features/auth/auth-context";
import type { UserRole } from "@/lib/types";

export const HOME_BY_ROLE: Record<UserRole, string> = {
  patient: "/panel",
  dermatologist: "/doctor",
  admin: "/admin",
  receptionist: "/recepcja",
};

type RoleGuardProps = {
  roles: UserRole[];
  children: ReactNode;
  /** Strona zmiany hasła — bez przekierowania wymuszonej zmiany hasła */
  allowPasswordChange?: boolean;
};

export function RoleGuard({ roles, children, allowPasswordChange }: RoleGuardProps) {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (loading) {
      return;
    }
    if (!user) {
      router.replace("/login");
      return;
    }
    if (user.must_change_password && !allowPasswordChange) {
      router.replace("/zmiana-hasla");
      return;
    }
    if (!roles.includes(user.role)) {
      router.replace(HOME_BY_ROLE[user.role]);
    }
  }, [user, loading, roles, router, allowPasswordChange]);

  if (loading) {
    return (
      <div className="flex flex-1 items-center justify-center py-24 text-zinc-500">
        Ładowanie…
      </div>
    );
  }

  if (!user || !roles.includes(user.role)) {
    return null;
  }

  return <>{children}</>;
}
