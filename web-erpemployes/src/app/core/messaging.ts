/**
 * Links that open the founder's own WhatsApp or email app with a message
 * ready. The application sends nothing itself: the founder presses send.
 */

/** wa.me needs an international number; otherwise WhatsApp asks for the contact. */
export function whatsappUrl(phone: string, text: string): string {
    const trimmed = (phone ?? '').trim();
    const digits = trimmed.replace(/\D/g, '').replace(/^00/, '');
    const international = trimmed.startsWith('+') || trimmed.startsWith('00');
    const target = international && digits.length >= 8 ? digits : '';
    return `https://wa.me/${target}?text=${encodeURIComponent(text)}`;
}

export function mailtoUrl(email: string, subject: string, body: string): string {
    return `mailto:${email ?? ''}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}
