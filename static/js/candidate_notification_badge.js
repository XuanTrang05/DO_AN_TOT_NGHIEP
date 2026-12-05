
(function () {

    async function loadNotificationUnreadBadge() {

        const badge =
            document.getElementById(
                "notificationUnreadBadge"
            );

        if (!badge) {
            return;
        }

        const token =
            localStorage.getItem(
                "access_token"
            );

        if (!token) {

            badge.textContent = "";

            badge.classList.remove(
                "show"
            );

            return;
        }

        try {

            const response = await fetch(
                "/thong-bao/chua-doc/tong",
                {
                    headers: {
                        Authorization:
                            "Bearer " + token
                    }
                }
            );

            const result =
                await response.json();

            if (
                !response.ok
                ||
                !result.success
            ) {
                return;
            }

            const total =
                Number(
                    result.total || 0
                );

            if (total > 0) {

                badge.textContent =
                    total > 99
                        ? "99+"
                        : String(total);

                badge.classList.add(
                    "show"
                );

            } else {

                badge.textContent = "";

                badge.classList.remove(
                    "show"
                );
            }

        } catch (error) {

            console.error(
                "Khong the tai badge thong bao:",
                error
            );
        }
    }


    window.loadNotificationUnreadBadge =
        loadNotificationUnreadBadge;


    if (
        document.readyState === "loading"
    ) {

        document.addEventListener(
            "DOMContentLoaded",
            loadNotificationUnreadBadge
        );

    } else {

        loadNotificationUnreadBadge();
    }

})();
