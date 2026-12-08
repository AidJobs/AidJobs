'use client';

import { Copy, Linkedin, Mail, MessageCircle, Share2 } from 'lucide-react';
import { useState } from 'react';
import Tip from './Tip';

type Props = {
  title: string;
  text: string;
  /** Absolute share URL (canonical host). */
  url: string;
};

/** Share / copy / WhatsApp / LinkedIn / email for UX-25 category landings. */
export default function LandingShare({ title, text, url }: Props) {
  const [toast, setToast] = useState<string | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2200);
  };

  const nativeShare = async () => {
    try {
      if (navigator.share) {
        await navigator.share({ title, text, url });
        return;
      }
      await navigator.clipboard.writeText(url);
      showToast('Link copied');
    } catch {
      /* dismissed */
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      showToast('Link copied');
    } catch {
      showToast('Could not copy');
    }
  };

  const wa = `https://wa.me/?text=${encodeURIComponent(`${text}\n${url}`)}`;
  const li = `https://www.linkedin.com/sharing/share-offsite/?url=${encodeURIComponent(url)}`;
  const mail = `mailto:?subject=${encodeURIComponent(title)}&body=${encodeURIComponent(`${text}\n\n${url}\n`)}`;

  return (
    <div className="aj-landing-share">
      <Tip label="Share: WhatsApp, LinkedIn, email, or copy link">
        <button type="button" className="aj-icon-btn" onClick={nativeShare} aria-label="Share this page">
          <Share2 size={15} strokeWidth={1.8} />
        </button>
      </Tip>
      <Tip label="Copy link">
        <button type="button" className="aj-icon-btn" onClick={copy} aria-label="Copy link">
          <Copy size={15} strokeWidth={1.8} />
        </button>
      </Tip>
      <Tip label="WhatsApp">
        <a className="aj-icon-btn" href={wa} target="_blank" rel="noopener noreferrer" aria-label="Share on WhatsApp">
          <MessageCircle size={15} strokeWidth={1.8} />
        </a>
      </Tip>
      <Tip label="LinkedIn">
        <a className="aj-icon-btn" href={li} target="_blank" rel="noopener noreferrer" aria-label="Share on LinkedIn">
          <Linkedin size={15} strokeWidth={1.8} />
        </a>
      </Tip>
      <Tip label="Email this page">
        <a className="aj-icon-btn" href={mail} aria-label="Email this page">
          <Mail size={15} strokeWidth={1.8} />
        </a>
      </Tip>
      {toast && (
        <span className="aj-landing-toast" role="status">
          {toast}
        </span>
      )}
    </div>
  );
}
