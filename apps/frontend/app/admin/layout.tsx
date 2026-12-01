import type { Metadata } from 'next';
import { Toaster } from 'sonner';
import AdminLayoutClient from '@/components/AdminLayoutClient';

export const metadata: Metadata = {
  robots: { index: false, follow: false, nocache: true },
};

export default function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <>
      <AdminLayoutClient>
        {children}
      </AdminLayoutClient>
      <Toaster position="top-right" />
    </>
  );
}
