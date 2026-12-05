import type { Metadata } from 'next';
import { Toaster } from 'sonner';
import AdminLayoutClient from '@/components/AdminLayoutClient';

export const metadata: Metadata = {
  robots: { index: false, follow: false, nocache: true },
  icons: {
    icon: [
      { url: '/brand/favicon.svg', type: 'image/svg+xml' },
      { url: '/brand/icon-32.png', sizes: '32x32', type: 'image/png' },
    ],
    apple: [{ url: '/brand/apple-touch-icon.png', sizes: '180x180', type: 'image/png' }],
  },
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
