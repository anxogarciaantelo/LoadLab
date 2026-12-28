import html
import re
import streamlit as st


# SVG inline estándar de Material Design (viewBox 0 0 24 24) a prueba de fallos de carga de fuentes en Streamlit.
_MATERIAL_SVG_PATHS = {
    "bar_chart": '<path d="M4 9h4v11H4zm12 4h4v7h-4zm-6-9h4v16h-4z"/>',
    "bolt": '<path d="M11 21h-1l1-7H7.5c-.58 0-.57-.32-.38-.66.19-.34.05-.08.07-.12C8.48 10.94 10.42 7.54 13 3h1l-1 7h3.5c.49 0 .56.33.47.51l-.07.15C12.96 17.55 11 21 11 21z"/>',
    "calendar_month": '<path d="M19 4h-1V2h-2v2H8V2H6v2H5c-1.11 0-1.99.9-1.99 2L3 20c0 1.1.89 2 2 2h14c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2zm0 16H5V10h14v10zm0-12H5V6h14v2zM9 14H7v-2h2v2zm4 0h-2v-2h2v2zm4 0h-2v-2h2v2zm-8 4H7v-2h2v2zm4 0h-2v-2h2v2zm4 0h-2v-2h2v2z"/>',
    "cancel": '<path d="M12 2C6.47 2 2 6.47 2 12s4.47 10 10 10 10-4.47 10-10S17.53 2 12 2zm5 13.59L15.59 17 12 13.41 8.41 17 7 15.59 10.59 12 7 8.41 8.41 7 12 10.59 15.59 7 17 8.41 13.41 12 17 15.59z"/>',
    "check_circle": '<path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z"/>',
    "developer_board": '<path d="M22 9V7h-2V5c0-1.1-.9-2-2-2H4c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2v-2h2v-2h-2v-2h2v-2h-2V9h2zm-4 10H4V5h14v14zM6 13h5v4H6zm6-6h4v3h-4zM6 7h5v5H6zm6 4h4v6h-4z"/>',
    "directions_run": '<path d="M13.49 5.48c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm-3.6 13.9 1-4.4 2.1 2v6h2v-7.5l-2.1-2 .6-3c1.3 1.5 3.3 2.5 5.5 2.5v-2c-1.9 0-3.5-1-4.3-2.4l-1-1.6c-.4-.6-1-1-1.7-1-.3 0-.5.1-.8.1l-5.2 2.2v4.7h2v-3.4l1.8-.7-1.6 8.1-4.9-1-.4 2 7 1.4z"/>',
    "electric_bolt": '<path d="M14.69 2.21 4.33 11.49c-.64.58-.28 1.65.58 1.73L13 14l-4.85 6.76c-.22.31-.19.74.08 1.01.3.3.77.31 1.08.02l10.36-9.28c.64-.58.28-1.65-.58-1.73L11 10l4.85-6.76c.22-.31.19-.74-.08-1.01-.3-.3-.77-.31-1.08-.02z"/>',
    "emergency": '<path d="m20.79 9.23-2-3.46-4.79 2.77V3h-4v5.54L5.21 5.77l-2 3.46L8 12l-4.79 2.77 2 3.46L10 15.46V21h4v-5.54l4.79 2.77 2-3.46L16 12z"/>',
    "error": '<path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/>',
    "fitness_center": '<path d="M20.57 14.86 22 13.43 20.57 12 17 15.57 8.43 7 12 3.43 10.57 2 9.14 3.43 7.71 2 5.57 4.14 4.14 2.71 2.71 4.14l1.43 1.43L2 7.71l1.43 1.43L2 10.57 3.43 12 7 8.43 15.57 17 12 20.57 13.43 22l1.43-1.43L16.29 22l2.14-2.14 1.43 1.43 1.43-1.43-1.43-1.43L22 16.29z"/>',
    "flag": '<path d="M14.4 6 14 4H5v17h2v-7h5.6l.4 2h7V6z"/>',
    "groups": '<path d="M12 12.75c1.63 0 3.07.39 4.24.9 1.08.48 1.76 1.56 1.76 2.73V18H6v-1.61c0-1.18.68-2.26 1.76-2.73 1.17-.52 2.61-.91 4.24-.91zM4 13c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm1.13 1.1c-.37-.06-.74-.1-1.13-.1-.99 0-1.93.21-2.78.58C.48 14.9 0 15.62 0 16.43V18h4.5v-1.61c0-.83.23-1.61.63-2.29zM20 13c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm4 3.43c0-.81-.48-1.53-1.22-1.85-.85-.37-1.79-.58-2.78-.58-.39 0-.76.04-1.13.1.4.68.63 1.46.63 2.29V18H24v-1.57zM12 6c1.66 0 3 1.34 3 3s-1.34 3-3 3-3-1.34-3-3 1.34-3 3-3z"/>',
    "healing": '<path d="m17.73 12.02 3.98-3.98a.996.996 0 0 0 0-1.41l-4.34-4.34a.996.996 0 0 0-1.41 0l-3.98 3.98L8 2.29a1.001 1.001 0 0 0-1.41 0L2.25 6.63a.996.996 0 0 0 0 1.41l3.98 3.98L2.25 16a.996.996 0 0 0 0 1.41l4.34 4.34c.39.39 1.02.39 1.41 0l3.98-3.98 3.98 3.98c.2.2.45.29.71.29s.51-.1.71-.29l4.34-4.34a.996.996 0 0 0 0-1.41l-3.99-3.98zM12 9c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm-4.71 1.96L3.66 7.34l3.63-3.63 3.62 3.62-3.62 3.63zM10 13c-.55 0-1-.45-1-1s.45-1 1-1 1 .45 1 1-.45 1-1 1zm2 2c-.55 0-1-.45-1-1s.45-1 1-1 1 .45 1 1-.45 1-1 1zm2-4c.55 0 1 .45 1 1s-.45 1-1 1-1-.45-1-1 .45-1 1-1zm2.66 9.34-3.63-3.62 3.63-3.63 3.62 3.62-3.62 3.63z"/>',
    "hourglass_empty": '<path d="M6 2v6h.01L6 8.01 10 12l-4 4 .01.01H6V22h12v-5.99h-.01L18 16l-4-4 4-3.99-.01-.01H18V2H6zm10 14.5V20H8v-3.5l4-4 4 4zm-4-5-4-4V4h8v3.5l-4 4z"/>',
    "info": '<path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z"/>',
    "local_fire_department": '<path d="M13.5.67s.74 2.65.74 4.8c0 2.06-1.35 3.73-3.41 3.73-2.07 0-3.63-1.67-3.63-3.73l.03-.36C5.21 7.51 4 10.62 4 14c0 4.42 3.58 8 8 8s8-3.58 8-8C20 8.61 17.41 3.8 13.5.67zM11.71 19c-1.78 0-3.22-1.4-3.22-3.14 0-1.62 1.05-2.76 2.81-3.12 1.77-.36 3.6-1.21 4.62-2.58.39 1.29.59 2.65.59 4.04 0 2.65-2.15 4.8-4.8 4.8z"/>',
    "location_on": '<path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5a2.5 2.5 0 0 1 0-5 2.5 2.5 0 0 1 0 5z"/>',
    "lock": '<path d="M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2z"/>',
    "monitoring": '<path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm0 16H5V5h14v14z"/><path d="M7 12h2v5H7zm8-5h2v10h-2zm-4 7h2v3h-2zm0-4h2v2h-2z"/>',
    "notifications_active": '<path d="M7.58 4.08 6.15 2.65C3.75 4.48 2.17 7.3 2.03 10.5h2a8.445 8.445 0 0 1 3.55-6.42zm12.39 6.42h2c-.15-3.2-1.73-6.02-4.12-7.85l-1.42 1.43a8.495 8.495 0 0 1 3.54 6.42zM18 11c0-3.07-1.64-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.63 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2v-5zm-6 11c.14 0 .27-.01.4-.04.65-.14 1.18-.58 1.44-1.18.1-.24.15-.5.15-.78h-4c.01 1.1.9 2 2.01 2z"/>',
    "person": '<path d="M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"/>',
    "picture_as_pdf": '<path d="M20 2H8c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-8.5 7.5c0 .83-.67 1.5-1.5 1.5H9v2H7.5V7H10c.83 0 1.5.67 1.5 1.5v1zm5 2c0 .83-.67 1.5-1.5 1.5h-2.5V7H15c.83 0 1.5.67 1.5 1.5v3zm4-3H19v1h1.5V11H19v2h-1.5V7h3v1.5zM9 9.5h1v-1H9v1zM4 6H2v14c0 1.1.9 2 2 2h14v-2H4V6zm10 5.5h1v-3h-1v3z"/>',
    "psychology": '<path d="M13 8.57c-.79 0-1.43.64-1.43 1.43s.64 1.43 1.43 1.43 1.43-.64 1.43-1.43-.64-1.43-1.43-1.43z"/><path d="M13 3C9.25 3 6.2 5.94 6.02 9.64L4.1 12.2c-.25.33-.01.8.4.8H6v3c0 1.1.9 2 2 2h1v3h7v-4.68c2.36-1.12 4-3.53 4-6.32 0-3.87-3.13-7-7-7zm3 7c0 .13-.01.26-.02.39l.83.66c.08.06.1.16.05.25l-.8 1.39c-.05.09-.16.12-.24.09l-.99-.4c-.21.16-.43.29-.67.39l-.15 1.06c-.01.1-.1.17-.2.17h-1.6c-.1 0-.18-.07-.2-.17l-.15-1.06c-.24-.1-.47-.23-.67-.39l-.99.4c-.09.03-.2 0-.24-.09l-.8-1.39c-.05-.09-.03-.19.05-.25l.83-.66C10.01 10.26 10 10.13 10 10c0-.13.01-.26.02-.39l-.83-.66c-.08-.06-.1-.16-.05-.25l.8-1.39c.05-.09.16-.12.24-.09l.99.4c.21-.16.43-.29.67-.39l.15-1.06c.02-.1.1-.17.2-.17h1.6c.1 0 .18.07.2.17l.15 1.06c.24.1.47.23.67.39l.99-.4c.09-.03.2 0 .24.09l.8 1.39c.05.09.03.19-.05.25l-.83.66c.01.13.02.26.02.39z"/>',
    "route": '<path d="M19 15.18V7c0-2.21-1.79-4-4-4s-4 1.79-4 4v10c0 1.1-.9 2-2 2s-2-.9-2-2V8.82C8.16 8.4 9 7.3 9 6c0-1.66-1.34-3-3-3S3 4.34 3 6c0 1.3.84 2.4 2 2.82V17c0 2.21 1.79 4 4 4s4-1.79 4-4V7c0-1.1.9-2 2-2s2 .9 2 2v8.18c-1.16.41-2 1.51-2 2.82 0 1.66 1.34 3 3 3s3-1.34 3-3c0-1.3-.84-2.4-2-2.82z"/>',
    "shield": '<path d="M12 1 3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4zm0 10.99h7c-.53 4.12-3.28 7.79-7 8.94V12H5V6.3l7-3.11v8.8z"/>',
    "speed": '<path d="m20.38 8.57-1.23 1.85a8 8 0 0 1-.22 7.58H5.07A8 8 0 0 1 15.58 6.85l1.85-1.23A10 10 0 0 0 3.35 19a2 2 0 0 0 1.72 1h13.85a2 2 0 0 0 1.74-1 10 10 0 0 0-.27-10.44zm-9.79 6.84a2 2 0 0 0 2.83 0l5.66-8.49-8.49 5.66a2 2 0 0 0 0 2.83z"/>',
    "sports_score": '<path d="M11 6H9V4h2v2zm4-2h-2v2h2V4zM9 14h2v-2H9v2zm10-4V8h-2v2h2zm0 4v-2h-2v2h2zm-6 0h2v-2h-2v2zm6-10h-2v2h2V4zm-6 4V6h-2v2h2zm-6 2V8h2V6H7V4H5v16h2v-8h2v-2H7zm8 2h2v-2h-2v2zm-4-2v2h2v-2h-2zM9 8v2h2V8H9zm4 2h2V8h-2v2zm2-4v2h2V6h-2z"/>',
    "sports_soccer": '<path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 3.3 1.35-.95a8 8 0 0 1 4.38 3.34l-.39 1.34-1.35.46L13 6.7V5.3zm-3.35-.95L11 5.3v1.4L7.01 9.49l-1.35-.46-.39-1.34a8.01 8.01 0 0 1 4.38-3.34zM7.08 17.11l-1.14.1A7.938 7.938 0 0 1 4 12c0-.12.01-.23.02-.35l1-.73 1.38.48 1.46 4.34-.78 1.37zm7.42 2.48c-.79.26-1.63.41-2.5.41s-1.71-.15-2.5-.41l-.69-1.49.64-1.1h5.11l.64 1.11-.7 1.48zM14.27 15H9.73l-1.35-4.02L12 8.44l3.63 2.54L14.27 15zm3.79 2.21-1.14-.1-.79-1.37 1.46-4.34 1.39-.47 1 .73c.01.11.02.22.02.34 0 1.99-.73 3.81-1.94 5.21z"/>',
    "sync": '<path d="M12 4V1L8 5l4 4V6c3.31 0 6 2.69 6 6 0 1.01-.25 1.97-.7 2.8l1.46 1.46A7.93 7.93 0 0 0 20 12c0-4.42-3.58-8-8-8zm0 14c-3.31 0-6-2.69-6-6 0-1.01.25-1.97.7-2.8L5.24 7.74A7.93 7.93 0 0 0 4 12c0 4.42 3.58 8 8 8v3l4-4-4-4v3z"/>',
    "traffic": '<path d="M20 10h-3V8.86c1.72-.45 3-2 3-3.86h-3V4c0-.55-.45-1-1-1H8c-.55 0-1 .45-1 1v1H4c0 1.86 1.28 3.41 3 3.86V10H4c0 1.86 1.28 3.41 3 3.86V15H4c0 1.86 1.28 3.41 3 3.86V20c0 .55.45 1 1 1h8c.55 0 1-.45 1-1v-1.14c1.72-.45 3-2 3-3.86h-3v-1.14c1.72-.45 3-2 3-3.86zm-8 9c-1.11 0-2-.9-2-2s.89-2 2-2 2 .9 2 2-.89 2-2 2zm0-5c-1.11 0-2-.9-2-2s.89-2 2-2 2 .9 2 2-.89 2-2 2zm0-5c-1.11 0-2-.9-2-2s.89-2 2-2 2 .9 2 2-.89 2-2 2z"/>',
    "verified": '<path d="m23 12-2.44-2.79.34-3.69-3.61-.82-1.89-3.2L12 2.96 8.6 1.5 6.71 4.69 3.1 5.5l.34 3.7L1 12l2.44 2.79-.34 3.7 3.61.82L8.6 22.5l3.4-1.47 3.4 1.46 1.89-3.19 3.61-.82-.34-3.69L23 12zm-12.91 4.72-3.8-3.81 1.48-1.48 2.32 2.33 5.85-5.87 1.48 1.48-7.33 7.35z"/>',
    "warning": '<path d="M1 21h22L12 2 1 21zm12-3h-2v-2h2v2zm0-4h-2v-4h2v4z"/>',
    "accessibility_new": '<path d="M20.5 6c-2.61.7-5.67 1-8.5 1s-5.89-.3-8.5-1L3 8c1.86.5 4 .83 6 1v13h2v-6h2v6h2V9c2-.17 4.14-.5 6-1l-.5-2zM12 6c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2z"/>',
    "add_circle": '<path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm5 11h-4v4h-2v-4H7v-2h4V7h2v4h4v2z"/>',
    "analytics": '<path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm0 16H5V5h14v14zM7 12h2v5H7zm8-5h2v10h-2zm-4 7h2v3h-2zm0-4h2v2h-2z"/>',
    "arrow_back": '<path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z"/>',
    "edit_note": '<path d="M3 10h11v2H3v-2zm0-2h11V6H3v2zm0 8h7v-2H3v2zm15.01-3.13.71-.71a.996.996 0 0 1 1.41 0l.71.71c.39.39.39 1.02 0 1.41l-.71.71-2.12-2.12zm-.71.71-5.3 5.3V21h2.12l5.3-5.3-2.12-2.12z"/>',
    "filter_alt": '<path d="M10 18h4v-2h-4v2zM3 6v2h18V6H3zm3 7h12v-2H6v2z"/>',
    "history": '<path d="M13 3a9 9 0 0 0-9 9H1l3.89 3.89.07.14L9 12H6c0-3.87 3.13-7 7-7s7 3.13 7 7-3.13 7-7 7c-1.93 0-3.68-.79-4.94-2.06l-1.42 1.42A8.954 8.954 0 0 0 13 21a9 9 0 0 0 0-18zm-1 5v5l4.28 2.54.72-1.21-3.5-2.08V8H12z"/>',
    "scale": '<path d="M14 11V8c4.56-.58 8-3.1 8-6H2c0 2.9 3.44 5.42 8 6v3c-3.68.73-8 3.61-8 11h6v-2H4.13c.93-6.83 6.65-7.2 7.87-7.2s6.94.37 7.87 7.2H16v2h6c0-7.39-4.32-10.27-8-11zm-2-5c-2.61 0-5.13-.76-6.97-2h13.94c-1.84 1.24-4.36 2-6.97 2zm0 10c-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3-1.34-3-3-3zm0 4c-.55 0-1-.45-1-1s.45-1 1-1 1 .45 1 1-.45 1-1 1z"/>',
    "search": '<path d="M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/>',
    "straighten": '<path d="M21 6H3c-1.1 0-2 .9-2 2v8c0 1.1.9 2 2 2h18c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2zm0 10H3V8h2v4h2V8h2v4h2V8h2v4h2V8h2v4h2V8h2v8z"/>',
    "undo": '<path d="M12.5 8c-2.65 0-5.05.99-6.9 2.6L2 7v9h9l-3.62-3.62c1.39-1.16 3.16-1.88 5.12-1.88 3.54 0 6.55 2.31 7.6 5.5l2.37-.78C21.08 11.03 17.15 8 12.5 8z"/>',
    "visibility": '<path d="M12 4.5C7 4.5 2.73 7.61 1 12c1.73 4.39 6 7.5 11 7.5s9.27-3.11 11-7.5c-1.73-4.39-6-7.5-11-7.5zM12 17c-2.76 0-5-2.24-5-5s2.24-5 5-5 5 2.24 5 5-2.24 5-5 5zm0-8c-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3-1.34-3-3-3z"/>',
}


def esc_html(val):
    """Escapa texto dinámico para inyección segura en HTML (prevención XSS)."""
    if val is None:
        return ""
    return html.escape(str(val), quote=True)


def _clean_icon_name(name):
    """Normaliza el formato ':material/<icono>:' o '<icono>' a un identificador seguro."""
    if not name:
        return ""
    txt = str(name).strip()
    if txt.startswith(":material/") and txt.endswith(":"):
        txt = txt[len(":material/"):-1]
    elif txt.startswith(":material/"):
        txt = txt[len(":material/"):]
    txt = txt.strip()
    if re.fullmatch(r"[a-z0-9_]+", txt):
        return txt
    return ""


def material_icon(name, size="1.15rem", color=None, extra_style="", css_class=""):
    """Devuelve un SVG inline limpio de Material Design (jamás imprime texto literal si falla la fuente)."""
    safe_name = _clean_icon_name(name)
    if not safe_name:
        return ""
    path_markup = _MATERIAL_SVG_PATHS.get(safe_name, _MATERIAL_SVG_PATHS["info"])
    styles = [
        "display: inline-flex",
        "align-items: center",
        "justify-content: center",
        "vertical-align: middle",
        "line-height: 1",
        "flex-shrink: 0",
        f"width: {size}",
        f"height: {size}",
    ]
    if color:
        styles.append(f"color: {color}")
    if extra_style:
        styles.append(extra_style.rstrip(";"))
    style_attr = "; ".join(styles)
    cls = f"ll-svg-icon {css_class}".strip()
    return (
        f'<span class="{cls}" style="{style_attr};" aria-hidden="true">'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="100%" height="100%" fill="currentColor">'
        f'{path_markup}</svg></span>'
    )


def render_section_header(titulo, icono="", subtitulo="", compact=False):
    """Renderiza un encabezado de sección unificado con icono SVG Material y subtítulo opcional."""
    ico_html = material_icon(icono, size="1.2rem", color="#C5A059") if icono else ""
    sub_html = f'<span class="ll-section-sub" style="color:#94a3b8; font-size:0.78rem; font-weight:600;">{esc_html(subtitulo)}</span>' if subtitulo else ""
    cls = "ll-section-header ll-section-header--compact" if compact else "ll-section-header"
    marg = "4px 0 8px 0" if compact else "10px 0 12px 0"
    pad_b = "4px" if compact else "6px"
    html_out = (
        f'<div class="{cls}" style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin:{marg}; padding-bottom:{pad_b}; border-bottom:1px solid rgba(255,255,255,0.07);">'
        f'<h3 class="ll-section-title" style="display:inline-flex; align-items:center; gap:8px; color:#f8fafc; font-size:1.05rem; font-weight:800; letter-spacing:-0.01em; margin:0;">{ico_html}<span>{esc_html(titulo)}</span></h3>'
        f'{sub_html}'
        f'</div>'
    )
    st.markdown(html_out, unsafe_allow_html=True)


def render_kpi_card(titulo, valor, subtitulo="", icono="", color_borde="#C5A059", tendencia=None, tooltip=""):
    """Tarjeta KPI unificada con iluminación cenital, tipografía tabular y soporte seguro de icono/tooltip."""
    tendencia_html = ""
    if tendencia is not None:
        val_t = tendencia.get("valor", 0)
        inverso = tendencia.get("inverso", False)
        texto_personalizado = tendencia.get("texto", "vs Sem. Ant.")

        if val_t > 0.5:
            color = "#ef4444" if inverso else "#10b981"
            flecha = "▲"
        elif val_t < -0.5:
            color = "#10b981" if inverso else "#ef4444"
            flecha = "▼"
        else:
            color = "#94a3b8"
            flecha = "▬"

        if "semana" in str(texto_personalizado):
            texto_personalizado = "igual esta semana"

        tendencia_html = (
            f'<div class="font-mono-hud ll-kpi-trend" style="color:{color}; font-size:0.76rem; font-weight:700; margin-top:7px; line-height:1.2; text-align:center;">'
            f'{flecha} {abs(val_t):.1f}% '
            f'<span style="font-family:Plus Jakarta Sans, sans-serif;">{esc_html(texto_personalizado)}</span>'
            f'</div>'
        )

    ico_html = material_icon(icono, size="1rem", color=color_borde) if icono else ""
    tt_attr = f' title="{esc_html(tooltip)}"' if tooltip else ""
    tt_icon = material_icon("info", size="0.95rem", color="#94a3b8") if tooltip else ""
    cursor_style = "cursor: help;" if tooltip else ""
    sub_html = (
        f'<p class="ll-kpi-sub" style="color:{color_borde}; font-size:0.7rem; font-weight:700; margin:6px 0 0 0; text-align:center; line-height:1.25;">{esc_html(subtitulo)}</p>'
        if subtitulo
        else ""
    )

    html_card = (
        f'<div class="ll-kpi-card"{tt_attr} '
        f'style="background: radial-gradient(120% 100% at 50% 0%, {color_borde}18 0%, #111318 70%); '
        f'border: 1px solid rgba(255,255,255,0.07); border-top: 2px solid {color_borde}; border-radius: 10px; '
        f'padding: 12px 11px; box-shadow: 0 8px 18px -4px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.08); '
        f'display: flex; flex-direction: column; justify-content: center; height: 100%; {cursor_style}">'
        f'<div class="ll-kpi-head" style="display:flex; align-items:center; justify-content:space-between; gap:6px; margin-bottom:6px;">'
        f'<p class="ll-kpi-title" style="color:#94a3b8; font-size:0.74rem; font-weight:800; margin:0; text-transform:uppercase; letter-spacing:0.6px; line-height:1.15; word-break:break-word; display:inline-flex; align-items:center; gap:5px;">{ico_html}<span>{esc_html(titulo)}</span></p>'
        f'{tt_icon}'
        f'</div>'
        f'<h2 class="font-mono-hud ll-kpi-value" style="color:#f8fafc; font-size:1.45rem; font-weight:800; margin:0; line-height:1.05; text-align:center;">{esc_html(valor)}</h2>'
        f'{tendencia_html}'
        f'{sub_html}'
        f'</div>'
    )
    st.markdown(html_card, unsafe_allow_html=True)


def render_kpi_dual_card(titulo, val_d, val_i, lbl_d="Der", lbl_i="Izq", tooltip="", color_borde="#C5A059"):
    """Tarjeta KPI bilateral unificada (Derecha / Izquierda) con estilo Spotlight."""
    tt_attr = f' title="{esc_html(tooltip)}"' if tooltip else ""
    tt_icon = material_icon("info", size="0.95rem", color="#94a3b8") if tooltip else ""
    cursor_style = "cursor: help;" if tooltip else ""

    html_card = (
        f'<div class="ll-kpi-card"{tt_attr} '
        f'style="background: radial-gradient(120% 100% at 50% 0%, {color_borde}18 0%, #111318 70%); '
        f'border: 1px solid rgba(255,255,255,0.07); border-top: 2px solid {color_borde}; border-radius: 10px; '
        f'padding: 12px 11px; box-shadow: 0 8px 18px -4px rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.08); '
        f'display: flex; flex-direction: column; justify-content: center; height: 100%; {cursor_style}">'
        f'<div class="ll-kpi-head" style="display:flex; align-items:center; justify-content:space-between; gap:6px; margin-bottom:6px;">'
        f'<p class="ll-kpi-title" style="color:#94a3b8; font-size:0.74rem; font-weight:800; margin:0; text-transform:uppercase; letter-spacing:0.6px; line-height:1.15; word-break:break-word; display:inline-flex; align-items:center; gap:5px;">{esc_html(titulo)}</p>'
        f'{tt_icon}'
        f'</div>'
        f'<div style="display: flex; justify-content: space-evenly; align-items: center;">'
        f'<div style="text-align: center;">'
        f'<span style="font-size: 0.72rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;">{esc_html(lbl_d)}</span><br>'
        f'<span class="font-mono-hud" style="font-size: 1.4rem; font-weight: 800; color: #f8fafc;">{esc_html(val_d)}</span>'
        f'</div>'
        f'<div style="width: 1px; height: 28px; background-color: rgba(255,255,255,0.08);"></div>'
        f'<div style="text-align: center;">'
        f'<span style="font-size: 0.72rem; color: #94a3b8; font-weight: 700; text-transform: uppercase;">{esc_html(lbl_i)}</span><br>'
        f'<span class="font-mono-hud" style="font-size: 1.4rem; font-weight: 800; color: #f8fafc;">{esc_html(val_i)}</span>'
        f'</div>'
        f'</div>'
        f'</div>'
    )
    st.markdown(html_card, unsafe_allow_html=True)


def render_empty_state(icono, titulo, descripcion, accion_sugerida=None):
    """Renderiza una tarjeta moderna Dark Mode para pantallas sin datos con icono Material SVG real."""
    ico_html = material_icon(icono, size="3rem", color="#C5A059")
    if not ico_html:
        ico_html = material_icon("info", size="3rem", color="#C5A059")
    html_accion = (
        f'<p class="ll-empty-action" style="color:#C5A059; font-weight:800; font-size:0.82rem; margin-top:16px; text-transform:uppercase; letter-spacing:0.05em;">{esc_html(accion_sugerida)}</p>'
        if accion_sugerida
        else ""
    )
    html_box = (
        f'<div class="ll-empty-state" style="background-color:#111318; border:2px dashed #1c1f26; border-radius:12px; padding:44px 20px; text-align:center; margin:18px 0; box-shadow:0 4px 12px rgba(0,0,0,0.25);">'
        f'<div class="ll-empty-icon" style="margin-bottom:12px; opacity:0.92; display:flex; justify-content:center;">{ico_html}</div>'
        f'<h3 class="ll-empty-title" style="color:#f8fafc; font-weight:800; font-size:1.2rem; margin:0 0 8px 0; text-transform:uppercase;">{esc_html(titulo)}</h3>'
        f'<p class="ll-empty-desc" style="color:#94a3b8; font-size:0.92rem; max-width:500px; margin:0 auto; line-height:1.5;">{esc_html(descripcion)}</p>'
        f'{html_accion}'
        f'</div>'
    )
    st.markdown(html_box, unsafe_allow_html=True)


def render_alert_card(jugador, nivel, alertas, avatar_html="", meta_txt=""):
    """Renderiza una tarjeta de alerta de vestuario con espaciado limpio y dato numérico separado."""
    color_map = {
        "rojo": ("#ef4444", "rgba(239, 68, 68, 0.12)", "Riesgo alto"),
        "amarillo": ("#f59e0b", "rgba(245, 158, 11, 0.12)", "Atención"),
        "verde": ("#10b981", "rgba(16, 185, 129, 0.12)", "Óptimo"),
    }
    col, bg_tint, lbl_default = color_map.get(nivel, color_map["amarillo"])
    badge_txt = meta_txt if meta_txt else lbl_default
    avatar = avatar_html if avatar_html else material_icon("person", size="1.25rem", color="#94a3b8")

    items_html = []
    for al in (alertas or []):
        desc = str(al.get("desc", "")).strip()
        metric = str(al.get("metric", "")).strip()
        al_lvl = al.get("lvl", nivel)
        if al_lvl == "rojo":
            dot_col, ico_name = "#ef4444", "error"
        elif al_lvl == "amarillo":
            dot_col, ico_name = "#f59e0b", "warning"
        elif al_lvl == "contexto":
            dot_col, ico_name = "#94a3b8", "info"
        else:
            dot_col, ico_name = "#10b981", "check_circle"

        ico_al = material_icon(ico_name, size="0.95rem", color=dot_col)
        metric_html = (
            f' <span class="ll-alert-metric" style="font-family:\'JetBrains Mono\', monospace; color:#94a3b8; font-size:0.75rem; font-weight:600; white-space:nowrap;">({esc_html(metric)})</span>'
            if metric
            else ""
        )
        items_html.append(
            f'<div class="ll-alert-item" style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px 10px; padding:6px 9px; border-radius:6px; background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.05);">'
            f'<span class="ll-alert-desc" style="color:#f8fafc; font-size:0.84rem; font-weight:700; line-height:1.3; display:inline-flex; align-items:center; gap:6px;">'
            f'{ico_al}<strong>{esc_html(desc)}</strong>'
            f'</span>'
            f'{metric_html}'
            f'</div>'
        )

    card_html = (
        f'<div class="ll-alert-card" '
        f'style="background: radial-gradient(120% 100% at 100% 0%, {bg_tint} 0%, #111318 72%); '
        f'border: 1px solid {col}38; border-left: 4px solid {col}; border-radius: 10px; '
        f'padding: 13px 15px; margin-bottom: 12px; box-shadow: 0 6px 16px rgba(0,0,0,0.35);">'
        f'<div class="ll-alert-header" style="display:flex; align-items:center; justify-content:space-between; gap:10px; margin-bottom:9px;">'
        f'<div class="ll-alert-player" style="display:inline-flex; align-items:center; gap:8px; color:#f8fafc; font-size:0.96rem; font-weight:800;">{avatar}<span>{esc_html(jugador)}</span></div>'
        f'<span class="ll-alert-badge" style="font-size:0.68rem; font-weight:800; text-transform:uppercase; letter-spacing:0.4px; padding:3px 9px; border-radius:999px; white-space:nowrap; color:{col}; background:{bg_tint}; border:1px solid {col}45;">'
        f'{esc_html(badge_txt)}'
        f'</span>'
        f'</div>'
        f'<div class="ll-alert-list" style="display:flex; flex-direction:column; gap:6px;">{"".join(items_html)}</div>'
        f'</div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)


def render_microcycle_progress_bar(
    titulo,
    pct_partido,
    obj_min,
    obj_max,
    valor_actual_txt,
    ref_partido_txt,
    icono="directions_run",
    minutos_ref_partido=95,
):
    """Renderiza una barra de progreso de carga semanal (% vs partido) con banda objetivo."""
    pct_val = max(0.0, float(pct_partido or 0.0))
    escala_max = max(float(obj_max) * 1.25, pct_val * 1.05, 160.0)
    fill_w = min(100.0, (pct_val / escala_max) * 100.0)
    band_left = min(100.0, (float(obj_min) / escala_max) * 100.0)
    band_width = max(2.0, min(100.0 - band_left, ((float(obj_max) - float(obj_min)) / escala_max) * 100.0))

    if pct_val <= 0.0:
        col_estado = "#64748b"
    elif float(obj_min) <= pct_val <= float(obj_max):
        col_estado = "#10b981"
    elif pct_val > float(obj_max):
        col_estado = "#ef4444"
    else:
        col_estado = "#f59e0b"

    min_fill_px = "4px" if pct_val > 0.0 else "0px"
    ico_html = material_icon(icono, size="1.05rem", color="#C5A059")
    sep_html = '<span style="color:#475569; padding:0 2px;">·</span>'
    html_bar = (
        f'<div class="ll-progress-card" style="background: radial-gradient(120% 100% at 50% 0%, rgba(197,160,89,0.08) 0%, #111318 75%); border: 1px solid rgba(255,255,255,0.08); border-top: 2px solid rgba(197,160,89,0.35); border-radius: 10px; padding: 13px 15px; margin-bottom: 12px; box-shadow: 0 6px 16px rgba(0,0,0,0.35);">'
        f'<div class="ll-progress-top" style="display:flex; justify-content:space-between; align-items:center; gap:10px; margin-bottom:9px;">'
        f'<span class="ll-progress-label" style="display:inline-flex; align-items:center; gap:7px; color:#f8fafc; font-size:0.86rem; font-weight:800; text-transform:uppercase; letter-spacing:0.4px;">{ico_html}<span>{esc_html(titulo)}</span></span>'
        f'<span class="ll-progress-pct" style="font-family:\'JetBrains Mono\', monospace; font-size:1.05rem; font-weight:800; color:{col_estado}; white-space:nowrap;">{pct_val:.0f}%</span>'
        f'</div>'
        f'<div class="ll-progress-track" style="position:relative; height:10px; width:100%; background:#0b0e14; border:1px solid rgba(255,255,255,0.10); border-radius:999px; overflow:hidden; margin-bottom:9px;">'
        f'<div class="ll-progress-target-band" style="position:absolute; top:0; bottom:0; left:{band_left:.1f}%; width:{band_width:.1f}%; background:rgba(16,185,129,0.18); border-left:1px dashed rgba(16,185,129,0.65); border-right:1px dashed rgba(16,185,129,0.65); z-index:1;"></div>'
        f'<div class="ll-progress-fill" style="position:relative; height:100%; width:{fill_w:.1f}%; min-width:{min_fill_px}; background:{col_estado}; border-radius:999px; z-index:2; transition:width 0.35s ease;"></div>'
        f'</div>'
        f'<div class="ll-progress-meta" style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px 10px; color:#94a3b8; font-size:0.74rem; font-weight:600;">'
        f'<span style="white-space:nowrap;">Sem. actual: <strong style="color:#e2e8f0;">{esc_html(valor_actual_txt)}</strong></span>'
        f'{sep_html}'
        f'<span style="white-space:nowrap;">Ref. {int(minutos_ref_partido)}\': <strong style="color:#e2e8f0;">{esc_html(ref_partido_txt)}</strong></span>'
        f'{sep_html}'
        f'<span style="white-space:nowrap;">Obj: <strong style="color:#10b981;">{int(obj_min)}–{int(obj_max)}%</strong></span>'
        f'</div>'
        f'</div>'
    )
    st.markdown(html_bar, unsafe_allow_html=True)


def render_antro_card(
    titulo,
    badge_txt="",
    metricas=None,
    subtitulo="",
    pie_html="",
    color_borde="#C5A059",
    icono="calendar_month",
    avatar_html="",
    badge_color=None,
):
    """Renderiza una tarjeta Dark Mode unificada para valoraciones y jugadores en Antropometría."""
    b_col = badge_color or color_borde
    head_left = (
        f'<div style="display:inline-flex; align-items:center; gap:9px; min-width:0;">'
        f'{avatar_html if avatar_html else material_icon(icono, size="1.05rem", color=color_borde)}'
        f'<div style="min-width:0;">'
        f'<div style="color:#f8fafc; font-size:0.95rem; font-weight:800; line-height:1.15; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="{esc_html(titulo)}">{esc_html(titulo)}</div>'
        + (f'<div style="color:#94a3b8; font-size:0.72rem; font-weight:600; margin-top:2px;">{esc_html(subtitulo)}</div>' if subtitulo else "")
        + f'</div></div>'
    )
    badge_html = (
        f'<span class="font-mono-hud" style="font-size:0.66rem; font-weight:800; text-transform:uppercase; letter-spacing:0.4px; color:{b_col}; background:{b_col}18; border:1px solid {b_col}40; padding:2px 8px; border-radius:999px; white-space:nowrap;">{esc_html(badge_txt)}</span>'
        if badge_txt
        else ""
    )

    items = list(metricas or [])
    n_cols = max(len(items), 1)
    cells_html = []
    for m in items:
        lbl = esc_html(m.get("label", ""))
        val = esc_html(m.get("value", "-"))
        val_col = m.get("color", "#f8fafc")
        delta_txt = str(m.get("delta", "") or "").strip()
        delta_col = m.get("delta_color", "#94a3b8")
        d_html = (
            f'<div class="font-mono-hud" style="font-size:0.64rem; color:{delta_col}; font-weight:700; margin-top:2px;">{esc_html(delta_txt)}</div>'
            if delta_txt
            else ""
        )
        cells_html.append(
            f'<div style="text-align:center; padding:2px 4px;">'
            f'<span style="display:block; font-size:0.58rem; color:#94a3b8; font-weight:800; text-transform:uppercase; letter-spacing:0.35px; margin-bottom:2px;">{lbl}</span>'
            f'<strong class="font-mono-hud" style="font-size:0.9rem; color:{val_col}; font-weight:800; line-height:1.15;">{val}</strong>'
            f'{d_html}'
            f'</div>'
        )

    grid_html = (
        f'<div style="display:grid; grid-template-columns:repeat({n_cols}, 1fr); gap:6px; background:#0b0e14; border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:9px 7px; margin-top:10px;">'
        f'{"".join(cells_html)}'
        f'</div>'
        if items
        else ""
    )
    footer_div = (
        f'<div style="margin-top:8px; padding-top:7px; border-top:1px solid rgba(255,255,255,0.06);">{pie_html}</div>'
        if pie_html
        else ""
    )

    card_html = (
        f'<div class="ll-antro-card" style="background: radial-gradient(120% 100% at 50% 0%, {color_borde}16 0%, #111318 75%); '
        f'border:1px solid rgba(255,255,255,0.08); border-top:3px solid {color_borde}; border-radius:12px; '
        f'padding:13px 14px; margin-bottom:8px; box-shadow:0 8px 20px rgba(0,0,0,0.35);">'
        f'<div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">{head_left}{badge_html}</div>'
        f'{grid_html}'
        f'{footer_div}'
        f'</div>'
    )
    st.markdown(card_html, unsafe_allow_html=True)
