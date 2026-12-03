<?php

declare(strict_types=1);

require_once __DIR__ . '/config/cors.php';
require_once __DIR__ . '/controllers/MpiController.php';

applyCorsHeaders();

$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
$requestUri = $_SERVER['REQUEST_URI'] ?? '/';
$path = parse_url($requestUri, PHP_URL_PATH) ?: '/';

// Mendukung akses melalui subdirektori (misal XAMPP) maupun PHP built-in server.
$scriptDir = str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME'] ?? ''));
if ($scriptDir !== '/' && $scriptDir !== '.' && str_starts_with($path, $scriptDir)) {
    $path = substr($path, strlen($scriptDir));
}

if (str_starts_with($path, '/index.php')) {
    $path = substr($path, strlen('/index.php'));
}

$path = '/' . trim($path, '/');
$controller = new MpiController();

if ($method === 'GET' && ($path === '/' || $path === '/api/health')) {
    $controller->health();
}

if ($method === 'GET' && $path === '/api/mpi/operations') {
    $controller->operations();
}

if ($method === 'POST' && $path === '/api/mpi/run') {
    $controller->run();
}

sendJsonResponse(404, [
    'status' => 'error',
    'message' => "Endpoint {$method} {$path} tidak ditemukan.",
]);
