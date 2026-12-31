function dinhDangSo(giaTri) {
    return new Intl.NumberFormat('vi-VN').format(giaTri);
}

function veBieuDoTron(giaTri, nhan, tieuDe, donVi, maCanvas) {
    const canvas = document.getElementById(maCanvas);
    const bangMau = [
        '#2E86AB',
        '#F18F01',
        '#C73E1D',
        '#6A994E',
        '#8E6C8A',
        '#F2CC8F',
        '#577590',
        '#43AA8B',
        '#F94144',
        '#9B5DE5'
    ];

    return new Chart(canvas, {
        type: 'pie',
        data: {
            labels: nhan,
            datasets: [{
                label: tieuDe,
                data: giaTri,
                backgroundColor: giaTri.map(
                    (_, index) => bangMau[index % bangMau.length]
                ),
                borderColor: '#ffffff',
                borderWidth: 2
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { position: 'bottom' },
                tooltip: {
                    callbacks: {
                        label: (context) => (
                            `${context.label}: ${dinhDangSo(context.parsed)} ${donVi}`
                        ).trim()
                    }
                }
            }
        }
    });
}

function veBieuDoDuong(giaTri, nhan, tieuDe, donVi, maCanvas) {
    const canvas = document.getElementById(maCanvas);

    return new Chart(canvas, {
        type: 'line',
        data: {
            labels: nhan,
            datasets: [{
                label: tieuDe,
                data: giaTri,
                borderColor: '#2E86AB',
                backgroundColor: 'rgba(46, 134, 171, 0.18)',
                borderWidth: 3,
                pointBackgroundColor: '#2E86AB',
                pointRadius: 4,
                fill: true,
                tension: 0.25
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: {
                        callback: (giaTriTruc) => dinhDangSo(giaTriTruc)
                    }
                }
            },
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: (context) => (
                            `${dinhDangSo(context.parsed.y)} ${donVi}`
                        ).trim()
                    }
                }
            }
        }
    });
}
